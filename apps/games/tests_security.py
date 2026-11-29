from django.test import TestCase
from rest_framework.test import APIClient

from apps.games.models import Game, SubtitleVariant
from apps.licenses.models import License
from apps.users.models import User


class GameDownloadSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.paid_game = Game.objects.create(
            id='stray',
            slug='stray',
            title='Stray',
            cover='https://subgame.uz/stray.jpg',
            price='25 000 so‘m',
            subtitle_price='25 000 so‘m',
            subtitle_download_url='https://example.com/secret-stray-sub.zip',
            has_dubbing=True,
            dubbing_price='35 000 so‘m',
            dubbing_download_url='https://example.com/secret-stray-dub.zip',
        )
        SubtitleVariant.objects.create(
            game=self.paid_game,
            key='steam',
            label='Steam',
            subtitle_download_url='https://example.com/secret-stray-steam.zip',
        )
        self.free_game = Game.objects.create(
            id='free-demo',
            slug='free-demo',
            title='Free Demo',
            cover='https://subgame.uz/free.jpg',
            price='Tekin',
            subtitle_price='Bepul',
            subtitle_download_url='https://example.com/free-sub.zip',
        )
        self.buyer = User.objects.create_user(
            id='u_buyer',
            email='buyer@example.com',
            display_name='Buyer',
        )
        self.unpaid_user = User.objects.create_user(
            id='u_unpaid',
            email='unpaid@example.com',
            display_name='Unpaid',
        )
        self.admin = User.objects.create_user(
            id='u_admin',
            email='admin@example.com',
            display_name='Admin',
            role='admin',
            is_staff=True,
        )
        License.objects.create(
            id=f'{self.buyer.id}_{self.paid_game.id}',
            user=self.buyer,
            game=self.paid_game,
            edition='subtitle',
            game_title=self.paid_game.title,
            game_slug=self.paid_game.slug,
            status='active',
            payment_provider='click',
        )

    def test_anonymous_cannot_see_paid_download_urls(self):
        res = self.client.get('/api/v1/games/')
        self.assertEqual(res.status_code, 200)
        by_id = {g['id']: g for g in res.data}

        paid = by_id['stray']
        self.assertEqual(paid['subtitleDownloadUrl'], '')
        self.assertEqual(paid['dubbingDownloadUrl'], '')
        self.assertEqual(paid['variants'][0]['subtitleDownloadUrl'], '')

        free = by_id['free-demo']
        self.assertEqual(free['subtitleDownloadUrl'], 'https://example.com/free-sub.zip')

    def test_unpaid_user_cannot_see_paid_download_urls(self):
        self.client.force_authenticate(user=self.unpaid_user)
        res = self.client.get('/api/v1/games/stray/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['subtitleDownloadUrl'], '')
        self.assertEqual(res.data['dubbingDownloadUrl'], '')
        self.assertEqual(res.data['variants'][0]['subtitleDownloadUrl'], '')

    def test_licensed_buyer_sees_only_purchased_edition_url(self):
        self.client.force_authenticate(user=self.buyer)
        res = self.client.get('/api/v1/games/stray/')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data['subtitleDownloadUrl'], 'https://example.com/secret-stray-sub.zip')
        self.assertEqual(res.data['variants'][0]['subtitleDownloadUrl'], 'https://example.com/secret-stray-steam.zip')
        # Buyer only bought subtitle, not dubbing
        self.assertEqual(res.data['dubbingDownloadUrl'], '')

    def test_download_endpoint_enforces_auth_and_license(self):
        # Anonymous -> 401
        r_anon = self.client.get('/api/v1/games/stray/download/')
        self.assertEqual(r_anon.status_code, 401)

        # Authenticated without license -> 403
        self.client.force_authenticate(user=self.unpaid_user)
        r_unpaid = self.client.get('/api/v1/games/stray/download/')
        self.assertEqual(r_unpaid.status_code, 403)

        # Authenticated buyer for subtitle -> 302 redirect, dubbing -> 403
        self.client.force_authenticate(user=self.buyer)
        r_buyer_sub = self.client.get('/api/v1/games/stray/download/?edition=subtitle')
        self.assertEqual(r_buyer_sub.status_code, 302)
        r_buyer_dub = self.client.get('/api/v1/games/stray/download/?edition=dubbing')
        self.assertEqual(r_buyer_dub.status_code, 403)

    def test_admin_manage_endpoint_returns_raw_urls_only_to_admins(self):
        self.client.force_authenticate(user=self.unpaid_user)
        self.assertEqual(self.client.get('/api/v1/games/admin/manage/').status_code, 403)

        self.client.force_authenticate(user=self.admin)
        res = self.client.get('/api/v1/games/admin/manage/')
        self.assertEqual(res.status_code, 200)
        paid = next(g for g in res.data if g['id'] == 'stray')
        self.assertEqual(paid['subtitleDownloadUrl'], 'https://example.com/secret-stray-sub.zip')
        self.assertEqual(paid['dubbingDownloadUrl'], 'https://example.com/secret-stray-dub.zip')
