from rest_framework import serializers
from sync.models import Note, Conflict, SyncLog


class NoteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField(allow_blank=True, default='')
    content = serializers.CharField(allow_blank=True, default='')
    tags = serializers.ListField(
        child=serializers.CharField(),
        default=list
    )
    version = serializers.IntegerField(min_value=1, default=1)
    is_deleted = serializers.BooleanField(default=False)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class PullRequestSerializer(serializers.Serializer):
    last_sync_version = serializers.IntegerField(min_value=0, default=0)


class PullResponseSerializer(serializers.Serializer):
    changes = NoteSerializer(many=True)
    current_version = serializers.IntegerField()
    has_more = serializers.BooleanField()


class PushRequestSerializer(serializers.Serializer):
    changes = NoteSerializer(many=True)
    
    def validate_changes(self, value):
        if not value:
            raise serializers.ValidationError("Changes list cannot be empty")
        if len(value) > 100:
            raise serializers.ValidationError("Maximum 100 changes per request")
        return value


class ConflictSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    note_id = serializers.UUIDField(allow_null=True)
    device_id = serializers.UUIDField(allow_null=True)
    client_version = serializers.IntegerField()
    server_version = serializers.IntegerField()
    client_data = serializers.DictField()
    server_data = serializers.DictField()
    conflict_type = serializers.CharField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class ConflictListResponseSerializer(serializers.Serializer):
    conflicts = ConflictSerializer(many=True)
    total = serializers.IntegerField()


class ResolveConflictRequestSerializer(serializers.Serializer):
    conflict_id = serializers.UUIDField()
    resolution = serializers.ChoiceField(
        choices=['keep_client', 'keep_server', 'create_duplicate']
    )


class ResolveConflictResponseSerializer(serializers.Serializer):
    conflict_id = serializers.UUIDField()
    resolution = serializers.CharField()
    resolved_at = serializers.DateTimeField()
