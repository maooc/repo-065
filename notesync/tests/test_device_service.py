import pytest
import uuid
from sync.device_service import (
    DeviceService,
    WorkspaceNotFoundError,
    DeviceAlreadyRegisteredError
)
from sync.models import Workspace, Device


@pytest.mark.django_db
class TestDeviceService:
    def setup_method(self):
        self.service = DeviceService()

    def test_get_or_create_default_workspace(self):
        default_name = 'Default Workspace'
        
        assert Workspace.objects.count() == 0
        
        workspace1 = self.service.get_or_create_default_workspace()
        assert workspace1.name == default_name
        assert Workspace.objects.count() == 1
        
        workspace2 = self.service.get_or_create_default_workspace()
        assert workspace1.id == workspace2.id
        assert Workspace.objects.count() == 1

    def test_find_workspace_by_id(self):
        workspace = Workspace.objects.create(name='Test Workspace')
        
        found = self.service.find_workspace(workspace_id=str(workspace.id))
        assert found.id == workspace.id
        assert found.name == 'Test Workspace'

    def test_find_workspace_by_name(self):
        workspace = Workspace.objects.create(name='My Workspace')
        
        found = self.service.find_workspace(workspace_name='My Workspace')
        assert found.id == workspace.id
        assert found.name == 'My Workspace'

    def test_find_workspace_not_found_by_id(self):
        with pytest.raises(WorkspaceNotFoundError) as exc:
            self.service.find_workspace(workspace_id='00000000-0000-0000-0000-000000000000')
        
        assert 'not found' in str(exc.value)
        assert '00000000' in str(exc.value)

    def test_find_workspace_not_found_by_name(self):
        with pytest.raises(WorkspaceNotFoundError) as exc:
            self.service.find_workspace(workspace_name='Nonexistent Workspace')
        
        assert 'not found' in str(exc.value)
        assert 'Nonexistent Workspace' in str(exc.value)

    def test_find_workspace_invalid_uuid(self):
        with pytest.raises(WorkspaceNotFoundError) as exc:
            self.service.find_workspace(workspace_id='not-a-valid-uuid')
        
        assert 'not found' in str(exc.value)

    def test_get_existing_device_found(self, workspace):
        device = Device.objects.create(
            device_id='test-device',
            workspace=workspace,
            name='Test Device'
        )
        
        found = self.service.get_existing_device('test-device')
        assert found is not None
        assert found.id == device.id
        assert found.workspace == workspace

    def test_get_existing_device_not_found(self):
        found = self.service.get_existing_device('nonexistent-device')
        assert found is None

    def test_register_device_new_with_default_workspace(self):
        device_id = 'new-device-001'
        
        device, is_new = self.service.register_device(device_id=device_id)
        
        assert is_new is True
        assert device.device_id == device_id
        assert device.workspace is not None
        assert device.workspace.name == 'Default Workspace'
        assert 'Device' in device.name

    def test_register_device_new_with_workspace_id(self):
        workspace = Workspace.objects.create(name='Custom Workspace')
        device_id = 'new-device-002'
        
        device, is_new = self.service.register_device(
            device_id=device_id,
            workspace_id=str(workspace.id)
        )
        
        assert is_new is True
        assert device.workspace.id == workspace.id
        assert device.workspace.name == 'Custom Workspace'

    def test_register_device_new_with_workspace_name(self):
        workspace = Workspace.objects.create(name='Team Alpha')
        device_id = 'new-device-003'
        
        device, is_new = self.service.register_device(
            device_id=device_id,
            workspace_name='Team Alpha'
        )
        
        assert is_new is True
        assert device.workspace.id == workspace.id
        assert device.workspace.name == 'Team Alpha'

    def test_register_device_new_with_custom_name(self):
        device_id = 'new-device-004'
        
        device, is_new = self.service.register_device(
            device_id=device_id,
            device_name='My Custom Device'
        )
        
        assert is_new is True
        assert device.name == 'My Custom Device'

    def test_register_device_already_registered(self, workspace):
        device = Device.objects.create(
            device_id='existing-device',
            workspace=workspace,
            name='Existing Device'
        )
        
        with pytest.raises(DeviceAlreadyRegisteredError) as exc:
            self.service.register_device(device_id='existing-device')
        
        assert 'already registered' in str(exc.value)
        assert exc.value.device.id == device.id

    def test_register_device_invalid_workspace_id(self):
        with pytest.raises(WorkspaceNotFoundError):
            self.service.register_device(
                device_id='test-device',
                workspace_id='00000000-0000-0000-0000-000000000000'
            )

    def test_register_device_invalid_workspace_name(self):
        with pytest.raises(WorkspaceNotFoundError):
            self.service.register_device(
                device_id='test-device',
                workspace_name='Nonexistent Workspace'
            )

    def test_register_device_no_fallback_disabled(self):
        with pytest.raises(WorkspaceNotFoundError):
            self.service.register_device(
                device_id='test-device',
                allow_default_fallback=False
            )

    def test_get_or_register_device_new_no_workspace(self):
        device_id = 'new-auto-device-001'
        
        device, info = self.service.get_or_register_device(device_id=device_id)
        
        assert device is not None
        assert info['is_new'] is True
        assert info['workspace_mismatch'] is False
        assert info['actual_workspace'] is not None

    def test_get_or_register_device_new_with_workspace_id(self):
        workspace = Workspace.objects.create(name='Specific Workspace')
        device_id = 'new-auto-device-002'
        
        device, info = self.service.get_or_register_device(
            device_id=device_id,
            workspace_id=str(workspace.id)
        )
        
        assert info['is_new'] is True
        assert info['workspace_mismatch'] is False
        assert device.workspace.id == workspace.id

    def test_get_or_register_device_existing_same_workspace(self, workspace):
        device = Device.objects.create(
            device_id='existing-device-001',
            workspace=workspace,
            name='Test Device'
        )
        
        result_device, info = self.service.get_or_register_device(
            device_id='existing-device-001',
            workspace_id=str(workspace.id)
        )
        
        assert result_device.id == device.id
        assert info['is_new'] is False
        assert info['workspace_mismatch'] is False
        assert info['actual_workspace'] == str(workspace.id)
        assert info['requested_workspace'] == str(workspace.id)

    def test_get_or_register_device_existing_different_workspace(self, workspace):
        other_workspace = Workspace.objects.create(name='Other Workspace')
        device = Device.objects.create(
            device_id='existing-device-002',
            workspace=workspace,
            name='Test Device'
        )
        
        result_device, info = self.service.get_or_register_device(
            device_id='existing-device-002',
            workspace_id=str(other_workspace.id)
        )
        
        assert result_device.id == device.id
        assert result_device.workspace.id == workspace.id
        assert info['is_new'] is False
        assert info['workspace_mismatch'] is True
        assert info['actual_workspace'] == str(workspace.id)
        assert info['requested_workspace'] == str(other_workspace.id)

    def test_get_or_register_device_existing_ignores_invalid_workspace(self, workspace):
        device = Device.objects.create(
            device_id='existing-device-003',
            workspace=workspace,
            name='Test Device'
        )
        
        result_device, info = self.service.get_or_register_device(
            device_id='existing-device-003',
            workspace_id='00000000-0000-0000-0000-000000000000'
        )
        
        assert result_device.id == device.id
        assert result_device.workspace.id == workspace.id
        assert info['is_new'] is False
        assert info['workspace_mismatch'] is False
        assert info['requested_workspace'] is None

    def test_get_or_register_device_new_invalid_workspace(self):
        with pytest.raises(WorkspaceNotFoundError):
            self.service.get_or_register_device(
                device_id='new-invalid-ws-device',
                workspace_id='00000000-0000-0000-0000-000000000000'
            )

    def test_get_or_register_device_new_invalid_workspace_name(self):
        with pytest.raises(WorkspaceNotFoundError):
            self.service.get_or_register_device(
                device_id='new-invalid-ws-name-device',
                workspace_name='Nonexistent Workspace'
            )
