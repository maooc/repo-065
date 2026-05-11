import pytest
import uuid
from datetime import timedelta
from django.utils import timezone
from sync.services import SyncService
from sync.purge_service import PurgeService
from sync.models import Note, NoteRevision, Conflict, PurgedNote, PurgeLog


@pytest.mark.django_db
class TestSoftDeleteRecordsDeletedAt:
    def test_create_deleted_note_records_deleted_at(self, workspace, device):
        service = SyncService(workspace=workspace, device=device)
        
        note_id = '11111111-1111-1111-1111-111111111111'
        service._create_note(
            note_id=note_id,
            title='Deleted Note',
            content='Content',
            tags=[],
            is_deleted=True,
            version=1
        )
        
        note = Note.objects.get(id=note_id)
        assert note.is_deleted is True
        assert note.deleted_at is not None
        assert note.is_purged is False
        assert note.purged_at is None
    
    def test_update_note_to_deleted_records_deleted_at(self, workspace, device, note):
        service = SyncService(workspace=workspace, device=device)
        
        assert note.is_deleted is False
        assert note.deleted_at is None
        
        service._update_note(
            note=note,
            title='Updated Title',
            content='Updated Content',
            tags=[],
            is_deleted=True,
            new_version=2
        )
        
        note.refresh_from_db()
        assert note.is_deleted is True
        assert note.deleted_at is not None
        assert note.is_purged is False
    
    def test_restore_deleted_note_clears_deleted_at(self, workspace, device):
        service = SyncService(workspace=workspace, device=device)
        
        note_id = '11111111-1111-1111-1111-111111111111'
        note = service._create_note(
            note_id=note_id,
            title='Deleted Note',
            content='Content',
            tags=[],
            is_deleted=True,
            version=1
        )
        
        assert note.deleted_at is not None
        
        service._update_note(
            note=note,
            title='Restored Note',
            content='Content',
            tags=[],
            is_deleted=False,
            new_version=2
        )
        
        note.refresh_from_db()
        assert note.is_deleted is False
        assert note.deleted_at is None


@pytest.mark.django_db
class TestPurgeServiceEligibility:
    def test_count_notes_eligible_for_purge_none(self, workspace, device):
        purge_service = PurgeService(workspace=workspace)
        
        count = purge_service.count_notes_eligible_for_purge(retention_days=30)
        assert count == 0
    
    def test_count_notes_eligible_for_purge_with_old_deleted_note(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        Note.objects.create(
            workspace=workspace,
            title='Old Deleted Note',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        count = purge_service.count_notes_eligible_for_purge(retention_days=30)
        
        assert count == 1
    
    def test_count_notes_eligible_for_purge_with_recent_deleted_note(self, workspace, device):
        now = timezone.now()
        recent_date = now - timedelta(days=10)
        
        Note.objects.create(
            workspace=workspace,
            title='Recently Deleted Note',
            version=1,
            is_deleted=True,
            deleted_at=recent_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        count = purge_service.count_notes_eligible_for_purge(retention_days=30)
        
        assert count == 0
    
    def test_count_notes_eligible_for_purge_already_purged(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        Note.objects.create(
            workspace=workspace,
            title='Already Purged Note',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=True,
            purged_at=now - timedelta(days=10),
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        count = purge_service.count_notes_eligible_for_purge(retention_days=30)
        
        assert count == 0


@pytest.mark.django_db
class TestPurgeServiceConsistencyValidation:
    def test_validate_purge_consistency_valid_note(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Valid Note',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        validation = purge_service.validate_purge_consistency(note)
        
        assert validation['can_purge'] is True
        assert validation['issues'] == []
        assert validation['pending_conflicts'] == 0
    
    def test_validate_purge_consistency_not_deleted(self, workspace, device, note):
        purge_service = PurgeService(workspace=workspace)
        validation = purge_service.validate_purge_consistency(note)
        
        assert validation['can_purge'] is False
        assert 'Note is not marked as deleted' in validation['issues']
    
    def test_validate_purge_consistency_already_purged(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Already Purged',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=True,
            purged_at=now - timedelta(days=10),
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        validation = purge_service.validate_purge_consistency(note)
        
        assert validation['can_purge'] is False
        assert 'Note is already purged' in validation['issues']
    
    def test_validate_purge_consistency_no_deleted_at(self, workspace, device):
        note = Note.objects.create(
            workspace=workspace,
            title='Note Without deleted_at',
            version=1,
            is_deleted=True,
            deleted_at=None,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        validation = purge_service.validate_purge_consistency(note)
        
        assert validation['can_purge'] is False
        assert 'Note has no deleted_at timestamp' in validation['issues']


@pytest.mark.django_db
class TestPurgeServiceExecution:
    def test_dry_run_does_not_modify_data(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Old Note',
            content='Old Content',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note,
            version=1,
            title='Old Note',
            content='Old Content',
            tags=[],
            is_deleted=True,
            created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        result = purge_service.purge_eligible_notes(
            retention_days=30,
            dry_run=True
        )
        
        assert result['dry_run'] is True
        assert result['eligible_count'] == 1
        
        note.refresh_from_db()
        assert note.is_purged is False
        assert note.title == 'Old Note'
        assert NoteRevision.objects.filter(note=note).count() == 1
        assert PurgedNote.objects.count() == 0
        assert PurgeLog.objects.count() == 0
    
    def test_purge_clears_note_content(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Sensitive Title',
            content='Sensitive Content',
            tags=['secret', 'private'],
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note,
            version=1,
            title='Sensitive Title',
            content='Sensitive Content',
            tags=['secret', 'private'],
            is_deleted=True,
            created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        result = purge_service.purge_eligible_notes(
            retention_days=30,
            purge_type='test',
            triggered_by='pytest'
        )
        
        assert result['success'] is True
        assert result['notes_purged'] == 1
        assert result['revisions_deleted'] == 1
        
        note.refresh_from_db()
        assert note.is_purged is True
        assert note.purged_at is not None
        assert note.title == ''
        assert note.content == ''
        assert note.tags == []
        
        assert NoteRevision.objects.filter(note=note).count() == 0
        
        assert PurgedNote.objects.count() == 1
        purged_note = PurgedNote.objects.get()
        assert purged_note.original_note_id == note.id
        assert purged_note.original_title == 'Sensitive Title'
        assert purged_note.original_tags == ['secret', 'private']
        assert purged_note.revision_count == 1
        assert purged_note.deleted_at == old_date
        assert purged_note.purged_at is not None
        
        assert PurgeLog.objects.count() == 1
        purge_log = PurgeLog.objects.get()
        assert purge_log.notes_purged == 1
        assert purge_log.revisions_deleted == 1
        assert purge_log.purge_type == 'test'
        assert purge_log.triggered_by == 'pytest'


@pytest.mark.django_db
class TestPurgeConsistencyGuarantees:
    def test_incremental_sync_works_after_purge(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Old Note',
            content='Old Content',
            version=5,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note,
            version=5,
            title='Old Note',
            content='Old Content',
            tags=[],
            is_deleted=True,
            created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        note.refresh_from_db()
        
        sync_service = SyncService(workspace=workspace, device=device)
        result = sync_service.get_incremental_changes(last_sync_version=0)
        
        changes = result['changes']
        assert len(changes) == 1
        
        change = changes[0]
        assert change['id'] == str(note.id)
        assert change['version'] == 5
        assert change['is_deleted'] is True
        assert result['current_version'] == 5
    
    def test_conflict_audit_works_after_purge(self, workspace, device, device2, note):
        now = timezone.now()
        
        note.is_deleted = True
        note.deleted_at = now - timedelta(days=60)
        note.save()
        
        NoteRevision.objects.create(
            note=note,
            version=2,
            title='Modified by Device 2',
            content='Content',
            tags=[],
            is_deleted=True,
            created_by=device2
        )
        
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title',
            client_content='Client Content',
            client_tags=['client'],
            client_is_deleted=False,
            server_title='Server Title',
            server_content='Server Content',
            server_tags=['server'],
            server_is_deleted=True,
            conflict_type='concurrent_edit',
            reason='Test conflict',
            resolution='keep_server',
            resolved_at=now - timedelta(days=50),
            resolved_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        conflict.refresh_from_db()
        
        assert Conflict.objects.filter(id=conflict.id).exists()
        assert conflict.client_title == 'Client Title'
        assert conflict.client_content == 'Client Content'
        assert conflict.client_tags == ['client']
        assert conflict.server_title == 'Server Title'
        assert conflict.server_content == 'Server Content'
        assert conflict.server_tags == ['server']
        assert conflict.note_id == note.id
        assert conflict.resolution == 'keep_server'
    
    def test_purged_note_info_archives_metadata(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Important Note',
            content='Important Content',
            tags=['important', 'archived'],
            version=3,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note, version=1, title='V1', content='C1', tags=[], is_deleted=False, created_by=device
        )
        NoteRevision.objects.create(
            note=note, version=2, title='V2', content='C2', tags=[], is_deleted=False, created_by=device
        )
        NoteRevision.objects.create(
            note=note, version=3, title='Important Note', content='Important Content', 
            tags=['important', 'archived'], is_deleted=True, created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        info = purge_service.get_purged_note_info(str(note.id), include_revisions=True)
        
        assert info is not None
        assert info['original_note_id'] == str(note.id)
        assert info['version'] == 3
        assert info['original_title'] == 'Important Note'
        assert info['original_tags'] == ['important', 'archived']
        assert info['revision_count'] == 3
        assert info['deleted_at'] is not None
        assert info['purged_at'] is not None
        assert info['original_note_exists'] is True
        assert info['original_note_is_purged'] is True
        
        assert 'revisions' in info
        assert len(info['revisions']) == 3


@pytest.mark.django_db
class TestPurgeRevisionArchiving:
    def test_purge_archives_all_revisions_complete(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Test Note',
            content='Test Content',
            tags=['test'],
            version=3,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        rev1 = NoteRevision.objects.create(
            note=note, version=1, title='First Version', 
            content='First Content', tags=['draft'], 
            is_deleted=False, created_by=device
        )
        rev2 = NoteRevision.objects.create(
            note=note, version=2, title='Second Version', 
            content='Second Content', tags=['draft', 'review'], 
            is_deleted=False, created_by=device
        )
        rev3 = NoteRevision.objects.create(
            note=note, version=3, title='Final Version', 
            content='Final Content', tags=['final'], 
            is_deleted=True, created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        assert NoteRevision.objects.filter(note=note).count() == 0
        
        from sync.models import PurgedNoteRevision
        archived_revisions = list(PurgedNoteRevision.objects.filter(
            original_note_id=note.id
        ).order_by('version'))
        
        assert len(archived_revisions) == 3
        
        assert archived_revisions[0].version == 1
        assert archived_revisions[0].title == 'First Version'
        assert archived_revisions[0].content == 'First Content'
        assert archived_revisions[0].tags == ['draft']
        assert archived_revisions[0].is_deleted is False
        assert archived_revisions[0].created_by == device
        
        assert archived_revisions[1].version == 2
        assert archived_revisions[1].title == 'Second Version'
        assert archived_revisions[1].content == 'Second Content'
        assert archived_revisions[1].tags == ['draft', 'review']
        
        assert archived_revisions[2].version == 3
        assert archived_revisions[2].title == 'Final Version'
        assert archived_revisions[2].content == 'Final Content'
        assert archived_revisions[2].tags == ['final']
        assert archived_revisions[2].is_deleted is True
    
    def test_get_purged_note_revisions_returns_complete_history(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='History Note',
            content='History Content',
            version=2,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note, version=1, title='V1', content='Content 1', 
            tags=['v1'], is_deleted=False, created_by=device
        )
        NoteRevision.objects.create(
            note=note, version=2, title='V2 Deleted', content='Content 2', 
            tags=['v2'], is_deleted=True, created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        info = purge_service.get_purged_note_info(str(note.id), include_revisions=True)
        
        assert len(info['revisions']) == 2
        
        rev1 = info['revisions'][0]
        assert rev1['version'] == 1
        assert rev1['title'] == 'V1'
        assert rev1['content'] == 'Content 1'
        assert rev1['tags'] == ['v1']
        assert rev1['is_deleted'] is False
        assert rev1['created_by'] == str(device.id)
        
        rev2 = info['revisions'][1]
        assert rev2['version'] == 2
        assert rev2['title'] == 'V2 Deleted'
        assert rev2['content'] == 'Content 2'
        assert rev2['tags'] == ['v2']
        assert rev2['is_deleted'] is True
    
    def test_purged_revisions_linked_to_purged_note(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Linked Note',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note, version=1, title='V1', content='C1', 
            tags=[], is_deleted=True, created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        purge_service.purge_eligible_notes(retention_days=30)
        
        from sync.models import PurgedNote, PurgedNoteRevision
        
        purged_note = PurgedNote.objects.get(original_note_id=note.id)
        purged_revisions = list(PurgedNoteRevision.objects.filter(purged_note=purged_note))
        
        assert len(purged_revisions) == 1
        assert purged_revisions[0].purged_note == purged_note
        assert purged_revisions[0].original_note_id == note.id
        assert purged_revisions[0].workspace == workspace


@pytest.mark.django_db
class TestPurgeHistory:
    def test_get_purge_history(self, workspace, device):
        now = timezone.now()
        old_date = now - timedelta(days=60)
        
        note = Note.objects.create(
            workspace=workspace,
            title='Old Note',
            version=1,
            is_deleted=True,
            deleted_at=old_date,
            is_purged=False,
            created_by=device,
            updated_by=device
        )
        
        NoteRevision.objects.create(
            note=note, version=1, title='Old Note', content='', tags=[], 
            is_deleted=True, created_by=device
        )
        
        purge_service = PurgeService(workspace=workspace)
        
        assert purge_service.get_purge_history() == []
        
        purge_service.purge_eligible_notes(retention_days=30, purge_type='test')
        
        history = purge_service.get_purge_history()
        assert len(history) == 1
        assert history[0]['purge_type'] == 'test'
        assert history[0]['notes_purged'] == 1
        assert history[0]['revisions_deleted'] == 1
        assert history[0]['success'] is True
