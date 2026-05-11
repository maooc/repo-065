from django.utils.deprecation import MiddlewareMixin
from django.http import JsonResponse
from sync.device_service import DeviceService, WorkspaceNotFoundError


class DeviceMiddleware(MiddlewareMixin):
    def __init__(self, get_response=None):
        super().__init__(get_response)
        self.device_service = DeviceService()

    def process_request(self, request):
        device_id = request.META.get('HTTP_X_DEVICE_ID')
        
        if not device_id:
            return JsonResponse(
                {'error': 'X-Device-Id header is required'},
                status=400
            )
        
        workspace_id = request.META.get('HTTP_X_WORKSPACE_ID')
        workspace_name = request.META.get('HTTP_X_WORKSPACE_NAME')
        device_name = request.META.get('HTTP_X_DEVICE_NAME')
        
        try:
            device, info = self.device_service.get_or_register_device(
                device_id=device_id,
                workspace_id=workspace_id,
                workspace_name=workspace_name,
                device_name=device_name
            )
            
            request.device = device
            request.workspace = device.workspace
            request.device_registration_info = info
            
            return None
            
        except WorkspaceNotFoundError as e:
            return JsonResponse(
                {
                    'error': 'Invalid workspace',
                    'detail': str(e),
                    'code': 'WORKSPACE_NOT_FOUND'
                },
                status=400
            )
