import uuid
from typing import Optional, Tuple, Dict, Any
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from sync.models import Workspace, Device


class WorkspaceNotFoundError(Exception):
    pass


class DeviceAlreadyRegisteredError(Exception):
    def __init__(self, message: str, device: Device = None):
        super().__init__(message)
        self.device = device


class DeviceService:
    def __init__(self):
        self.default_workspace_name = settings.SYNC_CONFIG.get(
            'DEFAULT_WORKSPACE_NAME',
            'Default Workspace'
        )

    def get_or_create_default_workspace(self) -> Workspace:
        workspace, _ = Workspace.objects.get_or_create(
            name=self.default_workspace_name
        )
        return workspace

    def find_workspace(
        self,
        workspace_id: Optional[str] = None,
        workspace_name: Optional[str] = None
    ) -> Optional[Workspace]:
        if workspace_id:
            try:
                return Workspace.objects.get(id=workspace_id)
            except (Workspace.DoesNotExist, ValueError, ValidationError):
                raise WorkspaceNotFoundError(
                    f"Workspace with id '{workspace_id}' not found"
                )
        
        if workspace_name:
            try:
                return Workspace.objects.get(name=workspace_name)
            except Workspace.DoesNotExist:
                raise WorkspaceNotFoundError(
                    f"Workspace with name '{workspace_name}' not found"
                )
        
        return None

    def get_existing_device(self, device_id: str) -> Optional[Device]:
        try:
            return Device.objects.select_related('workspace').get(device_id=device_id)
        except Device.DoesNotExist:
            return None

    def register_device(
        self,
        device_id: str,
        workspace_id: Optional[str] = None,
        workspace_name: Optional[str] = None,
        device_name: Optional[str] = None,
        allow_default_fallback: bool = True
    ) -> Tuple[Device, bool]:
        existing_device = self.get_existing_device(device_id)
        if existing_device:
            raise DeviceAlreadyRegisteredError(
                f"Device '{device_id}' is already registered to workspace '{existing_device.workspace.name}'",
                device=existing_device
            )

        target_workspace = None
        
        if workspace_id or workspace_name:
            target_workspace = self.find_workspace(
                workspace_id=workspace_id,
                workspace_name=workspace_name
            )
        
        if target_workspace is None:
            if allow_default_fallback:
                target_workspace = self.get_or_create_default_workspace()
            else:
                raise WorkspaceNotFoundError(
                    "No valid workspace specified and default fallback is disabled"
                )

        with transaction.atomic():
            device = Device.objects.create(
                device_id=device_id,
                workspace=target_workspace,
                name=device_name or f'Device {device_id[:8]}'
            )
        
        return device, True

    def get_or_register_device(
        self,
        device_id: str,
        workspace_id: Optional[str] = None,
        workspace_name: Optional[str] = None,
        device_name: Optional[str] = None
    ) -> Tuple[Device, Dict[str, Any]]:
        existing_device = self.get_existing_device(device_id)
        
        if existing_device:
            workspace_mismatch = False
            requested_workspace = None
            
            if workspace_id or workspace_name:
                try:
                    requested_workspace = self.find_workspace(
                        workspace_id=workspace_id,
                        workspace_name=workspace_name
                    )
                except WorkspaceNotFoundError:
                    pass
            
            if requested_workspace and existing_device.workspace.id != requested_workspace.id:
                workspace_mismatch = True
            
            info = {
                'is_new': False,
                'workspace_mismatch': workspace_mismatch,
                'requested_workspace': str(requested_workspace.id) if requested_workspace else None,
                'actual_workspace': str(existing_device.workspace.id),
            }
            return existing_device, info

        target_workspace = None
        workspace_error = None
        
        if workspace_id or workspace_name:
            try:
                target_workspace = self.find_workspace(
                    workspace_id=workspace_id,
                    workspace_name=workspace_name
                )
            except WorkspaceNotFoundError as e:
                workspace_error = str(e)
        
        if workspace_error:
            raise WorkspaceNotFoundError(workspace_error)

        if target_workspace is None:
            target_workspace = self.get_or_create_default_workspace()

        with transaction.atomic():
            device = Device.objects.create(
                device_id=device_id,
                workspace=target_workspace,
                name=device_name or f'Device {device_id[:8]}'
            )
        
        info = {
            'is_new': True,
            'workspace_mismatch': False,
            'requested_workspace': str(target_workspace.id),
            'actual_workspace': str(target_workspace.id),
        }
        return device, info
