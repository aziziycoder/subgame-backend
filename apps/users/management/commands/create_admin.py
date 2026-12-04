import os
from django.core.management.base import BaseCommand
from apps.users.models import User


class Command(BaseCommand):
    help = 'Admin foydalanuvchini env orqali xavfsiz yaratadi (mavjud parolni qayta yozmaydi)'

    def handle(self, *args, **options):
        admin_email = os.getenv('DJANGO_ADMIN_EMAIL', '').strip()
        admin_password = os.getenv('DJANGO_ADMIN_PASSWORD', '').strip()

        if not admin_email:
            self.stdout.write(self.style.WARNING('DJANGO_ADMIN_EMAIL berilmagan — create_admin o‘tkazib yuborildi.'))
            return

        user = User.objects.filter(email=admin_email).first()
        if user:
            # Never overwrite an existing admin's password on container restart.
            updated = []
            if user.role != 'admin':
                user.role = 'admin'
                updated.append('role')
            if not user.is_staff:
                user.is_staff = True
                updated.append('is_staff')
            if not user.is_superuser:
                user.is_superuser = True
                updated.append('is_superuser')
            if updated:
                user.save(update_fields=updated)
            self.stdout.write(self.style.SUCCESS(f'Admin mavjud: {admin_email}'))
            return

        if not admin_password:
            self.stdout.write(
                self.style.WARNING('DJANGO_ADMIN_PASSWORD berilmagan — yangi superuser yaratilmadi.')
            )
            return

        user = User(
            id='admin_root',
            email=admin_email,
            display_name='Bosh Admin',
            role='admin',
            is_staff=True,
            is_superuser=True,
        )
        user.set_password(admin_password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f'Bosh admin yaratildi: {admin_email}'))
