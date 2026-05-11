import uuid
from datetime import timedelta
from typing import List, Dict, Optional, Any, Tuple
from django.db import transaction
from django.db.models import Q, Count
from django.utils import timezone
from django.conf import settings
from sync.models import (
    Workspace,
    Device,
    Note,
    NoteRevision,
    Conflict,
    PurgedNote,
    PurgedNoteRevision,
    PurgeLog,
)


class PurgeService:
    def __init__(self, workspace: Optional[Workspace] = None):
        self.workspace = workspace
        self.retention_config = getattr(settings, 'RETENTION_CONFIG', {
            'DEFAULT_RETENTION_DAYS': 30,
            'PURGE_BATCH_SIZE': 100,
            'REQUIRE_NO_PENDING_CONFLICTS': True,
        })

    def _get_default_retention_days(self) -> int:
        return self.retention_config.get('DEFAULT_RETENTION_DAYS', 30)

    def _get_purge_cutoff_time(self, retention_days: Optional[int] = None) -> timezone.datetime:
        days = retention_days if retention_days is not None else self._get_default_retention_days()
        return timezone.now() - timedelta(days=days)

    def count_notes_eligible_for_purge(self, retention_days: Optional[int] = None) -> int:
        cutoff_time = self._get_purge_cutoff_time(retention_days)
        
        queryset = Note.objects.filter(
            is_deleted=True,
            is_purged=False,
            deleted_at__lte=cutoff_time
        )
        
        if self.workspace:
            queryset = queryset.filter(workspace=self.workspace)
        
        return queryset.count()

    def get_notes_eligible_for_purge(
        self, 
        retention_days: Optional[int] = None, 
        limit: Optional[int] = None
    ) -> List[Note]:
        cutoff_time = self._get_purge_cutoff_time(retention_days)
        
        queryset = Note.objects.filter(
            is_deleted=True,
            is_purged=False,
            deleted_at__lte=cutoff_time
        ).select_related('workspace', 'created_by', 'updated_by')
        
        if self.workspace:
            queryset = queryset.filter(workspace=self.workspace)
        
        queryset = queryset.order_by('deleted_at')
        
        if limit:
            queryset = queryset[:limit]
        
        return list(queryset)

    def validate_purge_consistency(self, note: Note) -> Dict[str, Any]:
        issues = []
        warnings = []
        
        if not note.is_deleted:
            issues.append("Note is not marked as deleted")
        
        if note.is_purged:
            issues.append("Note is already purged")
        
        if note.deleted_at is None:
            issues.append("Note has no deleted_at timestamp")
        
        pending_conflicts = Conflict.objects.filter(
            note=note,
            resolution='pending'
        ).count()
        
        if pending_conflicts > 0:
            if self.retention_config.get('REQUIRE_NO_PENDING_CONFLICTS', True):
                issues.append(f"Note has {pending_conflicts} pending conflict(s)")
            else:
                warnings.append(f"Note has {pending_conflicts} pending conflict(s)")
        
        return {
            'can_purge': len(issues) == 0,
            'issues': issues,
            'warnings': warnings,
            'pending_conflicts': pending_conflicts,
        }

    def _purge_single_note(self, note: Note, purge_log: PurgeLog) -> Tuple[bool, int]:
        try:
            validation = self.validate_purge_consistency(note)
            if not validation['can_purge']:
                purge_log.errors_encountered += 1
                return False, 0
            
            revisions = list(NoteRevision.objects.filter(note=note).order_by('version'))
            revisions_count = len(revisions)
            
            conflict_count = Conflict.objects.filter(note=note).count()
            
            now = timezone.now()
            purged_note = PurgedNote.objects.create(
                original_note_id=note.id,
                workspace=note.workspace,
                version=note.version,
                is_deleted=True,
                deleted_at=note.deleted_at,
                purged_at=now,
                original_title=note.title,
                original_tags=note.tags,
                revision_count=revisions_count,
                conflict_count=conflict_count,
                created_by=note.created_by,
                deleted_by=note.updated_by if note.is_deleted else None,
            )
            
            self._archive_revisions(purged_note, revisions, note)
            
            NoteRevision.objects.filter(note=note).delete()
            
            note.title = ''
            note.content = ''
            note.tags = []
            note.is_purged = True
            note.purged_at = now
            note.save(update_fields=[
                'title', 'content', 'tags', 
                'is_purged', 'purged_at', 'updated_at'
            ])
            
            purge_log.revisions_deleted += revisions_count
            purge_log.notes_purged += 1
            
            return True, revisions_count
            
        except Exception as e:
            purge_log.errors_encountered += 1
            purge_log.success = False
            if purge_log.error_message:
                purge_log.error_message += f"\n{str(e)}"
            else:
                purge_log.error_message = str(e)
            return False, 0
    
    def _archive_revisions(self, purged_note: PurgedNote, revisions: List[NoteRevision], note: Note):
        purged_revisions = []
        for revision in revisions:
            purged_revisions.append(PurgedNoteRevision(
                purged_note=purged_note,
                original_note_id=note.id,
                workspace=note.workspace,
                version=revision.version,
                title=revision.title,
                content=revision.content,
                tags=revision.tags,
                is_deleted=revision.is_deleted,
                created_at=revision.created_at,
                created_by=revision.created_by,
            ))
        
        if purged_revisions:
            PurgedNoteRevision.objects.bulk_create(purged_revisions)

    def purge_eligible_notes(
        self,
        retention_days: Optional[int] = None,
        batch_size: Optional[int] = None,
        purge_type: str = 'manual',
        triggered_by: str = '',
        dry_run: bool = False
    ) -> Dict[str, Any]:
        actual_retention_days = retention_days if retention_days is not None else self._get_default_retention_days()
        actual_batch_size = batch_size if batch_size is not None else self.retention_config.get('PURGE_BATCH_SIZE', 100)
        
        eligible_notes = self.get_notes_eligible_for_purge(
            retention_days=actual_retention_days,
            limit=actual_batch_size
        )
        
        if dry_run:
            return {
                'dry_run': True,
                'eligible_count': len(eligible_notes),
                'eligible_notes': [
                    {
                        'id': str(note.id),
                        'title': note.title,
                        'deleted_at': note.deleted_at.isoformat() if note.deleted_at else None,
                        'version': note.version,
                    }
                    for note in eligible_notes
                ],
                'retention_days': actual_retention_days,
            }
        
        with transaction.atomic():
            purge_log = PurgeLog.objects.create(
                workspace=self.workspace,
                purge_type=purge_type,
                retention_days=actual_retention_days,
                triggered_by=triggered_by,
            )
            
            notes_purged = 0
            revisions_deleted = 0
            errors_encountered = 0
            
            for note in eligible_notes:
                success, revisions = self._purge_single_note(note, purge_log)
                if success:
                    notes_purged += 1
                    revisions_deleted += revisions
                else:
                    errors_encountered += 1
            
            purge_log.completed_at = timezone.now()
            purge_log.notes_purged = notes_purged
            purge_log.revisions_deleted = revisions_deleted
            purge_log.errors_encountered = errors_encountered
            purge_log.save()
            
            return {
                'purge_log_id': str(purge_log.id),
                'notes_purged': notes_purged,
                'revisions_deleted': revisions_deleted,
                'errors_encountered': errors_encountered,
                'retention_days': actual_retention_days,
                'started_at': purge_log.started_at.isoformat(),
                'completed_at': purge_log.completed_at.isoformat() if purge_log.completed_at else None,
                'success': purge_log.success,
            }

    def get_purge_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        queryset = PurgeLog.objects.all()
        
        if self.workspace:
            queryset = queryset.filter(workspace=self.workspace)
        
        queryset = queryset.select_related('workspace').order_by('-created_at')[:limit]
        
        result = []
        for log in queryset:
            result.append({
                'id': str(log.id),
                'workspace_id': str(log.workspace.id) if log.workspace else None,
                'workspace_name': log.workspace.name if log.workspace else None,
                'purge_type': log.purge_type,
                'retention_days': log.retention_days,
                'notes_purged': log.notes_purged,
                'revisions_deleted': log.revisions_deleted,
                'errors_encountered': log.errors_encountered,
                'triggered_by': log.triggered_by,
                'started_at': log.started_at.isoformat(),
                'completed_at': log.completed_at.isoformat() if log.completed_at else None,
                'success': log.success,
            })
        
        return result

    def get_purged_note_info(self, original_note_id: str, include_revisions: bool = True) -> Optional[Dict[str, Any]]:
        try:
            note_uuid = uuid.UUID(original_note_id)
        except ValueError:
            return None
        
        try:
            purged_note = PurgedNote.objects.select_related('workspace').get(
                original_note_id=note_uuid
            )
        except PurgedNote.DoesNotExist:
            return None
        
        try:
            original_note = Note.objects.get(id=note_uuid)
        except Note.DoesNotExist:
            original_note = None
        
        conflicts = Conflict.objects.filter(note_id=note_uuid).count()
        pending_conflicts = Conflict.objects.filter(
            note_id=note_uuid,
            resolution='pending'
        ).count()
        
        result = {
            'purged_note_id': str(purged_note.id),
            'original_note_id': str(purged_note.original_note_id),
            'workspace_id': str(purged_note.workspace.id),
            'workspace_name': purged_note.workspace.name,
            'version': purged_note.version,
            'is_deleted': purged_note.is_deleted,
            'deleted_at': purged_note.deleted_at.isoformat() if purged_note.deleted_at else None,
            'purged_at': purged_note.purged_at.isoformat(),
            'original_title': purged_note.original_title,
            'original_tags': purged_note.original_tags,
            'revision_count': purged_note.revision_count,
            'conflict_count': purged_note.conflict_count,
            'current_conflicts': conflicts,
            'pending_conflicts': pending_conflicts,
            'original_note_exists': original_note is not None,
            'original_note_is_purged': original_note.is_purged if original_note else None,
        }
        
        if include_revisions:
            result['revisions'] = self.get_purged_note_revisions(purged_note)
        
        return result
    
    def get_purged_note_revisions(self, purged_note: PurgedNote) -> List[Dict[str, Any]]:
        revisions = PurgedNoteRevision.objects.filter(
            purged_note=purged_note
        ).select_related('created_by').order_by('version')
        
        result = []
        for rev in revisions:
            result.append({
                'version': rev.version,
                'title': rev.title,
                'content': rev.content,
                'tags': rev.tags,
                'is_deleted': rev.is_deleted,
                'created_at': rev.created_at.isoformat() if rev.created_at else None,
                'created_by': str(rev.created_by.id) if rev.created_by else None,
            })
        
        return result

    def list_deleted_notes(
        self, 
        include_purged: bool = False,
        limit: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        queryset = Note.objects.filter(is_deleted=True)
        
        if self.workspace:
            queryset = queryset.filter(workspace=self.workspace)
        
        if not include_purged:
            queryset = queryset.filter(is_purged=False)
        
        queryset = queryset.select_related('workspace', 'created_by', 'updated_by').order_by('-deleted_at')
        
        if limit:
            queryset = queryset[:limit]
        
        result = []
        for note in queryset:
            revisions = NoteRevision.objects.filter(note=note).count()
            conflicts = Conflict.objects.filter(note=note).count()
            pending_conflicts = Conflict.objects.filter(note=note, resolution='pending').count()
            
            result.append({
                'id': str(note.id),
                'title': note.title,
                'version': note.version,
                'is_deleted': note.is_deleted,
                'deleted_at': note.deleted_at.isoformat() if note.deleted_at else None,
                'is_purged': note.is_purged,
                'purged_at': note.purged_at.isoformat() if note.purged_at else None,
                'revisions_count': revisions,
                'conflicts_count': conflicts,
                'pending_conflicts': pending_conflicts,
                'created_by': str(note.created_by.id) if note.created_by else None,
                'updated_by': str(note.updated_by.id) if note.updated_by else None,
            })
        
        return result
