from rest_framework import serializers
from .models import Issue, GameSuggestion


class IssueSerializer(serializers.ModelSerializer):
    class Meta:
        model = Issue
        fields = '__all__'
        read_only_fields = ('id', 'created_at')


class GameSuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = GameSuggestion
        fields = '__all__'
        read_only_fields = ('id', 'created_at')
