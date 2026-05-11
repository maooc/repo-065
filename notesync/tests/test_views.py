import pytest
import uuid
import json
from django.urls import reverse
from rest_framework import status
from sync.models import Workspace, Device, Note, NoteRevision, Conflict, SyncLog


@pytest.mark.django_db
class TestDeviceMiddleware:
    def test_missing_device_id_header(self, api_client):
        url = reverse('sync:status')
        response = api_client.get(url)
        assert response.status_code == 400
        assert 'X-Device-Id' in response.json()['error']
    
    def test_creates_new_device_and_workspace(self, api_client):
        device_id = 'new-device-001'
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device_id)
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device is not None
        assert device.workspace is not None
    
    def test_uses_existing_device(self, api_client, workspace, device):
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['device_id'] == str(device.id)
        assert data['device_name'] == device.name


@pytest.mark.django_db
class TestDeviceMiddlewareWithWorkspace:
    def test_new_device_with_workspace_id(self, api_client):
        workspace = Workspace.objects.create(name='Team Alpha')
        device_id = 'new-device-ws-id-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID=str(workspace.id)
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace.id
        assert device.workspace.name == 'Team Alpha'
        
        data = response.json()
        assert data['workspace_id'] == str(workspace.id)
        assert data['workspace_name'] == 'Team Alpha'

    def test_new_device_with_workspace_name(self, api_client):
        workspace = Workspace.objects.create(name='Team Beta')
        device_id = 'new-device-ws-name-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_NAME='Team Beta'
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace.id
        
        data = response.json()
        assert data['workspace_name'] == 'Team Beta'

    def test_new_device_with_invalid_workspace_id(self, api_client):
        device_id = 'new-device-invalid-ws-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID='00000000-0000-0000-0000-000000000000'
        )
        
        assert response.status_code == 400
        data = response.json()
        assert data['error'] == 'Invalid workspace'
        assert data['code'] == 'WORKSPACE_NOT_FOUND'
        assert 'not found' in data['detail']
        
        assert Device.objects.filter(device_id=device_id).count() == 0

    def test_new_device_with_invalid_workspace_name(self, api_client):
        device_id = 'new-device-invalid-ws-name-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_NAME='Nonexistent Workspace'
        )
        
        assert response.status_code == 400
        data = response.json()
        assert data['error'] == 'Invalid workspace'
        assert data['code'] == 'WORKSPACE_NOT_FOUND'
        
        assert Device.objects.filter(device_id=device_id).count() == 0

    def test_existing_device_ignores_workspace_id_header(self, api_client, workspace):
        other_workspace = Workspace.objects.create(name='Other Workspace')
        device = Device.objects.create(
            device_id='existing-device-ws-001',
            workspace=workspace,
            name='Test Device'
        )
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device.device_id,
            HTTP_X_WORKSPACE_ID=str(other_workspace.id)
        )
        
        assert response.status_code == 200
        
        device.refresh_from_db()
        assert device.workspace.id == workspace.id
        
        data = response.json()
        assert data['workspace_id'] == str(workspace.id)
        assert data['workspace_name'] == workspace.name

    def test_existing_device_ignores_workspace_name_header(self, api_client, workspace):
        Workspace.objects.create(name='Other Workspace')
        device = Device.objects.create(
            device_id='existing-device-ws-002',
            workspace=workspace,
            name='Test Device'
        )
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device.device_id,
            HTTP_X_WORKSPACE_NAME='Other Workspace'
        )
        
        assert response.status_code == 200
        
        device.refresh_from_db()
        assert device.workspace.id == workspace.id

    def test_new_device_with_device_name_header(self, api_client):
        device_id = 'new-device-with-name-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_DEVICE_NAME='My Custom Device'
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.name == 'My Custom Device'
        
        data = response.json()
        assert data['device_name'] == 'My Custom Device'

    def test_new_device_with_workspace_id_and_device_name(self, api_client):
        workspace = Workspace.objects.create(name='Engineering Team')
        device_id = 'new-device-full-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID=str(workspace.id),
            HTTP_X_DEVICE_NAME='Laptop - John'
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace.id
        assert device.name == 'Laptop - John'

    def test_compatibility_no_workspace_header_uses_default(self, api_client):
        device_id = 'compatible-device-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace is not None
        assert device.workspace.name == 'Default Workspace'

    def test_workspace_id_takes_precedence_over_name(self, api_client):
        workspace1 = Workspace.objects.create(name='Workspace One')
        workspace2 = Workspace.objects.create(name='Workspace Two')
        device_id = 'precedence-device-001'
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID=str(workspace1.id),
            HTTP_X_WORKSPACE_NAME='Workspace Two'
        )
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace1.id
        assert device.workspace.name == 'Workspace One'

    def test_existing_device_with_invalid_workspace_header_ignored(self, api_client, workspace):
        device = Device.objects.create(
            device_id='existing-invalid-ws-001',
            workspace=workspace,
            name='Test Device'
        )
        url = reverse('sync:status')
        
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device.device_id,
            HTTP_X_WORKSPACE_ID='00000000-0000-0000-0000-000000000000'
        )
        
        assert response.status_code == 200
        
        device.refresh_from_db()
        assert device.workspace.id == workspace.id


@pytest.mark.django_db
class TestWorkspaceIsolation:
    def test_new_device_request_workspace_is_correct(self, api_client):
        workspace_a = Workspace.objects.create(name='Workspace A')
        device_id = 'workspace-a-device-001'
        
        url = reverse('sync:status')
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID=str(workspace_a.id)
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data['workspace_id'] == str(workspace_a.id)
        assert data['workspace_name'] == 'Workspace A'
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace_a.id

    def test_push_to_workspace_a_not_visible_in_workspace_b(self, api_client):
        workspace_a = Workspace.objects.create(name='Workspace A')
        workspace_b = Workspace.objects.create(name='Workspace B')
        
        device_a_id = 'device-a-001'
        device_b_id = 'device-b-001'
        
        note_id = '11111111-1111-1111-1111-111111111111'
        
        push_url = reverse('sync:push')
        push_data = {
            'changes': [{
                'id': note_id,
                'title': 'Note in Workspace A',
                'content': 'Content A',
                'tags': ['a'],
                'version': 1,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            push_url,
            push_data,
            format='json',
            HTTP_X_DEVICE_ID=device_a_id,
            HTTP_X_WORKSPACE_ID=str(workspace_a.id)
        )
        assert response.status_code == 200
        
        pull_url = reverse('sync:pull')
        
        response_a = api_client.get(
            pull_url,
            HTTP_X_DEVICE_ID=device_a_id
        )
        assert response_a.status_code == 200
        data_a = response_a.json()
        assert len(data_a['changes']) == 1
        assert data_a['changes'][0]['title'] == 'Note in Workspace A'
        
        response_b = api_client.get(
            pull_url,
            HTTP_X_DEVICE_ID=device_b_id,
            HTTP_X_WORKSPACE_ID=str(workspace_b.id)
        )
        assert response_b.status_code == 200
        data_b = response_b.json()
        assert len(data_b['changes']) == 0
        
        assert Note.objects.filter(workspace=workspace_a).count() == 1
        assert Note.objects.filter(workspace=workspace_b).count() == 0

    def test_multiple_workspaces_push_isolation(self, api_client):
        workspace_a = Workspace.objects.create(name='Workspace Alpha')
        workspace_b = Workspace.objects.create(name='Workspace Beta')
        
        device_a_id = 'alpha-device-001'
        device_b_id = 'beta-device-001'
        
        note_a_id = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
        note_b_id = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
        
        push_url = reverse('sync:push')
        
        push_data_a = {
            'changes': [{
                'id': note_a_id,
                'title': 'Alpha Note',
                'version': 1,
                'is_deleted': False
            }]
        }
        
        push_data_b = {
            'changes': [{
                'id': note_b_id,
                'title': 'Beta Note',
                'version': 1,
                'is_deleted': False
            }]
        }
        
        api_client.post(
            push_url,
            push_data_a,
            format='json',
            HTTP_X_DEVICE_ID=device_a_id,
            HTTP_X_WORKSPACE_ID=str(workspace_a.id)
        )
        
        api_client.post(
            push_url,
            push_data_b,
            format='json',
            HTTP_X_DEVICE_ID=device_b_id,
            HTTP_X_WORKSPACE_ID=str(workspace_b.id)
        )
        
        pull_url = reverse('sync:pull')
        
        response_a = api_client.get(pull_url, HTTP_X_DEVICE_ID=device_a_id)
        data_a = response_a.json()
        assert len(data_a['changes']) == 1
        assert data_a['changes'][0]['title'] == 'Alpha Note'
        
        response_b = api_client.get(pull_url, HTTP_X_DEVICE_ID=device_b_id)
        data_b = response_b.json()
        assert len(data_b['changes']) == 1
        assert data_b['changes'][0]['title'] == 'Beta Note'
        
        assert Note.objects.filter(workspace=workspace_a).count() == 1
        assert Note.objects.filter(workspace=workspace_b).count() == 1
        
        note_a = Note.objects.get(workspace=workspace_a)
        assert note_a.title == 'Alpha Note'
        
        note_b = Note.objects.get(workspace=workspace_b)
        assert note_b.title == 'Beta Note'

    def test_sync_logs_isolated_by_workspace(self, api_client):
        workspace_a = Workspace.objects.create(name='Log Test A')
        workspace_b = Workspace.objects.create(name='Log Test B')
        
        device_a_id = 'log-device-a'
        device_b_id = 'log-device-b'
        
        status_url = reverse('sync:status')
        
        api_client.get(
            status_url,
            HTTP_X_DEVICE_ID=device_a_id,
            HTTP_X_WORKSPACE_ID=str(workspace_a.id)
        )
        
        api_client.get(
            status_url,
            HTTP_X_DEVICE_ID=device_b_id,
            HTTP_X_WORKSPACE_ID=str(workspace_b.id)
        )
        
        pull_url = reverse('sync:pull')
        
        api_client.get(pull_url, HTTP_X_DEVICE_ID=device_a_id)
        api_client.get(pull_url, HTTP_X_DEVICE_ID=device_b_id)
        
        device_a = Device.objects.get(device_id=device_a_id)
        device_b = Device.objects.get(device_id=device_b_id)
        
        assert device_a.workspace.id == workspace_a.id
        assert device_b.workspace.id == workspace_b.id
        
        assert SyncLog.objects.filter(workspace=workspace_a).count() == 1
        assert SyncLog.objects.filter(workspace=workspace_b).count() == 1
        
        log_a = SyncLog.objects.get(workspace=workspace_a)
        assert log_a.device.id == device_a.id
        
        log_b = SyncLog.objects.get(workspace=workspace_b)
        assert log_b.device.id == device_b.id

    def test_device_can_only_access_own_workspace_notes(self, api_client):
        workspace_a = Workspace.objects.create(name='Private A')
        workspace_b = Workspace.objects.create(name='Private B')
        
        Note.objects.create(
            workspace=workspace_a,
            title='Secret A',
            version=1
        )
        Note.objects.create(
            workspace=workspace_b,
            title='Secret B',
            version=1
        )
        
        device_a_id = 'device-in-a'
        device_b_id = 'device-in-b'
        
        pull_url = reverse('sync:pull')
        
        response_a = api_client.get(
            pull_url,
            HTTP_X_DEVICE_ID=device_a_id,
            HTTP_X_WORKSPACE_ID=str(workspace_a.id)
        )
        data_a = response_a.json()
        assert len(data_a['changes']) == 1
        assert data_a['changes'][0]['title'] == 'Secret A'
        
        response_b = api_client.get(
            pull_url,
            HTTP_X_DEVICE_ID=device_b_id,
            HTTP_X_WORKSPACE_ID=str(workspace_b.id)
        )
        data_b = response_b.json()
        assert len(data_b['changes']) == 1
        assert data_b['changes'][0]['title'] == 'Secret B'

    def test_status_returns_correct_workspace_info(self, api_client):
        workspace = Workspace.objects.create(name='My Custom Workspace')
        device_id = 'custom-workspace-device'
        
        url = reverse('sync:status')
        response = api_client.get(
            url,
            HTTP_X_DEVICE_ID=device_id,
            HTTP_X_WORKSPACE_ID=str(workspace.id),
            HTTP_X_DEVICE_NAME='My Test Device'
        )
        
        assert response.status_code == 200
        data = response.json()
        
        assert data['workspace_id'] == str(workspace.id)
        assert data['workspace_name'] == 'My Custom Workspace'
        assert data['device_name'] == 'My Test Device'
        
        device = Device.objects.get(device_id=device_id)
        assert device.workspace.id == workspace.id
        assert device.name == 'My Test Device'


@pytest.mark.django_db
class TestPullView:
    def test_pull_empty(self, api_client, workspace, device):
        url = reverse('sync:pull')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['changes'] == []
        assert data['current_version'] == 0
        assert data['has_more'] is False
        
        assert 'sync_log_id' in data
        assert 'from_version' in data
        assert 'to_version' in data
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.sync_type == 'pull'
        assert sync_log.from_version == 0
        assert sync_log.to_version == 0
    
    def test_pull_with_notes(self, api_client, workspace, device):
        note1 = Note.objects.create(
            workspace=workspace,
            title='Note 1',
            version=1,
            created_by=device,
            updated_by=device
        )
        note2 = Note.objects.create(
            workspace=workspace,
            title='Note 2',
            version=2,
            created_by=device,
            updated_by=device
        )
        
        url = reverse('sync:pull')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['changes']) == 2
        assert data['current_version'] == 2
        
        assert data['from_version'] == 0
        assert data['to_version'] == 2
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.sync_type == 'pull'
        assert sync_log.notes_synced == 2
        assert sync_log.from_version == 0
        assert sync_log.to_version == 2
        
        device.refresh_from_db()
        assert device.last_pulled_version == 2
        assert device.last_pull_at is not None
        assert device.last_sync_at is not None
    
    def test_pull_with_version_filter(self, api_client, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Note 1',
            version=1,
            created_by=device,
            updated_by=device
        )
        Note.objects.create(
            workspace=workspace,
            title='Note 2',
            version=2,
            created_by=device,
            updated_by=device
        )
        
        url = reverse('sync:pull')
        response = api_client.get(
            url,
            {'last_sync_version': 1},
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['changes']) == 1
        assert data['changes'][0]['title'] == 'Note 2'
        
        assert data['from_version'] == 1
        assert data['to_version'] == 2
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.notes_synced == 1
        assert sync_log.from_version == 1
        assert sync_log.to_version == 2


@pytest.mark.django_db
class TestPushView:
    def test_push_creates_note(self, api_client, workspace, device):
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'content': 'New Content',
                'tags': ['test'],
                'version': 1,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 1
        assert result['conflict_count'] == 0
        
        note = Note.objects.get(id=note_id)
        assert note.title == 'New Note'
    
    def test_push_updates_note(self, api_client, workspace, device, note):
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': str(note.id),
                'title': 'Updated Title',
                'content': 'Updated Content',
                'tags': ['updated'],
                'version': 2,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 1
        
        note.refresh_from_db()
        assert note.title == 'Updated Title'
        assert note.version == 2
    
    def test_push_creates_conflict(self, api_client, workspace, device, device2, note):
        NoteRevision.objects.create(
            note=note,
            version=2,
            title='Modified by Device 2',
            content='Content',
            tags=[],
            is_deleted=False,
            created_by=device2
        )
        note.version = 2
        note.title = 'Modified by Device 2'
        note.save()
        
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': str(note.id),
                'title': 'Modified by Device 1',
                'version': 2,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 0
        assert result['conflict_count'] == 1
        assert len(result['conflicts']) == 1
        
        conflict = Conflict.objects.get()
        assert conflict.resolution == 'pending'
    
    def test_push_empty_changes(self, api_client, workspace, device):
        url = reverse('sync:push')
        data = {'changes': []}
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_push_creates_sync_log(self, api_client, workspace, device):
        assert SyncLog.objects.count() == 0
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'content': 'Content',
                'tags': ['test'],
                'version': 1,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert SyncLog.objects.count() == 1
        sync_log = SyncLog.objects.get()
        
        assert sync_log.sync_type == 'push'
        assert sync_log.notes_synced == 1
        assert sync_log.device == device
        
        assert 'sync_log_id' in result
        assert result['sync_log_id'] == str(sync_log.id)
    
    def test_push_returns_version_range(self, api_client, workspace, device):
        device.last_pulled_version = 2
        device.save()
        
        Note.objects.create(
            workspace=workspace,
            title='Existing Note',
            version=3,
            created_by=device,
            updated_by=device
        )
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'version': 5,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert 'from_version' in result
        assert 'to_version' in result
        assert result['from_version'] == 2
        assert result['to_version'] == 5
        
        sync_log = SyncLog.objects.get()
        assert sync_log.from_version == 2
        assert sync_log.to_version == 5
    
    def test_push_updates_device_timestamps(self, api_client, workspace, device):
        assert device.last_push_at is None
        assert device.last_sync_at is None
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'version': 1,
                'is_deleted': False
            }]
        }
        
        api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        device.refresh_from_db()
        assert device.last_push_at is not None
        assert device.last_sync_at is not None


@pytest.mark.django_db
class TestConflictListView:
    def test_get_conflicts_empty(self, api_client, workspace, device):
        url = reverse('sync:conflicts')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['conflicts'] == []
        assert data['total'] == 0
    
    def test_get_pending_conflicts(self, api_client, workspace, device, note):
        Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            conflict_type='concurrent_edit',
            resolution='keep_client',
            resolved_by=device
        )
        
        url = reverse('sync:conflicts')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['conflicts']) == 1
        assert data['total'] == 1


@pytest.mark.django_db
class TestResolveConflictView:
    def test_resolve_conflict_keep_client(self, api_client, workspace, device, note):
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
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': str(conflict.id),
            'resolution': 'keep_client'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['resolution'] == 'keep_client'
        assert result['resolved_at'] is not None
        
        conflict.refresh_from_db()
        assert conflict.resolution == 'keep_client'
        
        note.refresh_from_db()
        assert note.title == 'Client Title'
    
    def test_resolve_invalid_conflict_id(self, api_client, workspace, device):
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': '00000000-0000-0000-0000-000000000000',
            'resolution': 'keep_client'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_resolve_invalid_resolution(self, api_client, workspace, device, note):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': str(conflict.id),
            'resolution': 'invalid_option'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400


@pytest.mark.django_db
class TestSyncStatusView:
    def test_get_status(self, api_client, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Active Note',
            version=1,
            is_deleted=False,
            created_by=device,
            updated_by=device
        )
        Note.objects.create(
            workspace=workspace,
            title='Deleted Note',
            version=1,
            is_deleted=True,
            created_by=device,
            updated_by=device
        )
        Conflict.objects.create(
            workspace=workspace,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        SyncLog.objects.create(
            device=device,
            workspace=workspace,
            sync_type='push'
        )
        
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        
        assert data['device_id'] == str(device.id)
        assert data['device_name'] == device.name
        assert data['workspace_id'] == str(workspace.id)
        assert data['workspace_name'] == workspace.name
        
        stats = data['stats']
        assert stats['active_notes'] == 1
        assert stats['deleted_notes'] == 1
        assert stats['pending_conflicts'] == 1
        assert stats['total_syncs'] == 1
