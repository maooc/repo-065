import uuid
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from sync.models import Workspace, Note
from sync.purge_service import PurgeService


class Command(BaseCommand):
    help = 'Manage and purge deleted notes after retention period'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            dest='dry_run',
            help='Preview which notes would be purged without actually purging',
        )
        parser.add_argument(
            '--list',
            action='store_true',
            dest='list',
            help='List all deleted notes (not yet purged)',
        )
        parser.add_argument(
            '--list-purged',
            action='store_true',
            dest='list_purged',
            help='List all purged notes from PurgedNote archive',
        )
        parser.add_argument(
            '--retention-days',
            type=int,
            dest='retention_days',
            default=None,
            help='Number of days to retain deleted notes before purging (overrides default config)',
        )
        parser.add_argument(
            '--workspace',
            type=str,
            dest='workspace',
            default=None,
            help='Limit purge to a specific workspace (name or UUID)',
        )
        parser.add_argument(
            '--batch-size',
            type=int,
            dest='batch_size',
            default=None,
            help='Maximum number of notes to purge in this run',
        )
        parser.add_argument(
            '--history',
            action='store_true',
            dest='history',
            help='Show purge history',
        )
        parser.add_argument(
            '--history-limit',
            type=int,
            dest='history_limit',
            default=20,
            help='Number of history records to show (default: 20)',
        )
        parser.add_argument(
            '--info',
            type=str,
            dest='info',
            default=None,
            help='Get detailed information about a purged note (by original note UUID)',
        )
        parser.add_argument(
            '--show-revisions',
            action='store_true',
            dest='show_revisions',
            help='Show full revision history when using --info',
        )
        parser.add_argument(
            '--include-purged',
            action='store_true',
            dest='include_purged',
            help='Include already purged notes when using --list',
        )
        parser.add_argument(
            '--yes',
            action='store_true',
            dest='yes',
            help='Skip confirmation prompt and proceed with purge',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        list_notes = options['list']
        list_purged = options['list_purged']
        retention_days = options['retention_days']
        workspace_identifier = options['workspace']
        batch_size = options['batch_size']
        show_history = options['history']
        history_limit = options['history_limit']
        info_note_id = options['info']
        show_revisions = options['show_revisions']
        include_purged = options['include_purged']
        skip_confirmation = options['yes']

        if info_note_id:
            self._handle_info(info_note_id, show_revisions)
            return

        if show_history:
            self._handle_history(history_limit, workspace_identifier)
            return

        if list_notes:
            self._handle_list(workspace_identifier, include_purged)
            return

        if list_purged:
            self._handle_list_purged(workspace_identifier)
            return

        self._handle_purge(
            dry_run=dry_run,
            retention_days=retention_days,
            workspace_identifier=workspace_identifier,
            batch_size=batch_size,
            skip_confirmation=skip_confirmation,
        )

    def _get_workspace(self, identifier):
        if not identifier:
            return None
        
        try:
            note_uuid = uuid.UUID(identifier)
            try:
                return Workspace.objects.get(id=note_uuid)
            except Workspace.DoesNotExist:
                pass
        except ValueError:
            pass
        
        try:
            return Workspace.objects.get(name=identifier)
        except Workspace.DoesNotExist:
            raise CommandError(f"Workspace not found: {identifier}")

    def _handle_info(self, note_id, show_revisions=False):
        try:
            note_uuid = uuid.UUID(note_id)
        except ValueError:
            raise CommandError(f"Invalid UUID: {note_id}")

        purge_service = PurgeService()
        info = purge_service.get_purged_note_info(str(note_uuid), include_revisions=show_revisions)
        
        if not info:
            self.stdout.write(self.style.WARNING(f"No purge information found for note: {note_id}"))
            try:
                note = Note.objects.get(id=note_uuid)
                self.stdout.write(f"\nNote exists in database:")
                self.stdout.write(f"  ID: {note.id}")
                self.stdout.write(f"  Title: {note.title}")
                self.stdout.write(f"  Is deleted: {note.is_deleted}")
                self.stdout.write(f"  Is purged: {note.is_purged}")
                if note.deleted_at:
                    self.stdout.write(f"  Deleted at: {note.deleted_at}")
                if note.purged_at:
                    self.stdout.write(f"  Purged at: {note.purged_at}")
            except Note.DoesNotExist:
                pass
            return

        self.stdout.write(self.style.SUCCESS(f"Purged note information:"))
        self.stdout.write(f"  Purged Note ID: {info['purged_note_id']}")
        self.stdout.write(f"  Original Note ID: {info['original_note_id']}")
        self.stdout.write(f"  Workspace: {info['workspace_name']} ({info['workspace_id']})")
        self.stdout.write(f"  Version: {info['version']}")
        self.stdout.write(f"  Original Title: {info['original_title']}")
        self.stdout.write(f"  Original Tags: {info['original_tags']}")
        self.stdout.write(f"  Deleted at: {info['deleted_at']}")
        self.stdout.write(f"  Purged at: {info['purged_at']}")
        self.stdout.write(f"  Revisions archived: {info['revision_count']}")
        self.stdout.write(f"  Conflicts at purge: {info['conflict_count']}")
        self.stdout.write(f"  Current conflicts: {info['current_conflicts']}")
        self.stdout.write(f"  Pending conflicts: {info['pending_conflicts']}")
        self.stdout.write(f"  Original note exists: {info['original_note_exists']}")
        if info['original_note_exists']:
            self.stdout.write(f"  Original note is purged: {info['original_note_is_purged']}")
        
        if show_revisions and info.get('revisions'):
            self.stdout.write("")
            self.stdout.write(self.style.SUCCESS(f"Archived Revision History ({len(info['revisions'])} revisions):"))
            self.stdout.write("-" * 80)
            
            for rev in info['revisions']:
                deleted_marker = " [DELETED]" if rev['is_deleted'] else ""
                self.stdout.write(f"\nVersion {rev['version']}{deleted_marker}")
                self.stdout.write(f"  Created at: {rev['created_at']}")
                if rev['created_by']:
                    self.stdout.write(f"  Created by: {rev['created_by']}")
                self.stdout.write(f"  Title: {rev['title'][:80]}{'...' if len(rev['title']) > 80 else ''}")
                if rev['tags']:
                    self.stdout.write(f"  Tags: {rev['tags']}")
                if rev['content']:
                    content_preview = rev['content'][:100]
                    if len(rev['content']) > 100:
                        content_preview += '...'
                    self.stdout.write(f"  Content preview: {content_preview}")

    def _handle_history(self, limit, workspace_identifier):
        workspace = self._get_workspace(workspace_identifier)
        purge_service = PurgeService(workspace=workspace)
        history = purge_service.get_purge_history(limit=limit)

        if not history:
            self.stdout.write(self.style.WARNING("No purge history found."))
            return

        self.stdout.write(self.style.SUCCESS(f"\nPurge History (last {len(history)} records):"))
        self.stdout.write("-" * 100)
        
        for entry in history:
            status = self.style.SUCCESS("SUCCESS") if entry['success'] else self.style.ERROR("FAILED")
            workspace_info = f" - {entry['workspace_name']}" if entry['workspace_name'] else ""
            self.stdout.write(
                f"[{entry['started_at']}] {entry['purge_type'].upper()}{workspace_info}"
            )
            self.stdout.write(
                f"  ID: {entry['id']} | Retention: {entry['retention_days']} days | Status: {status}"
            )
            self.stdout.write(
                f"  Notes purged: {entry['notes_purged']} | Revisions deleted: {entry['revisions_deleted']} | Errors: {entry['errors_encountered']}"
            )
            if entry['triggered_by']:
                self.stdout.write(f"  Triggered by: {entry['triggered_by']}")
            self.stdout.write("")

    def _handle_list(self, workspace_identifier, include_purged):
        workspace = self._get_workspace(workspace_identifier)
        purge_service = PurgeService(workspace=workspace)
        notes = purge_service.list_deleted_notes(include_purged=include_purged)

        if not notes:
            if include_purged:
                self.stdout.write(self.style.WARNING("No deleted notes found."))
            else:
                self.stdout.write(self.style.WARNING("No deleted notes pending purge found."))
            return

        status_text = "deleted notes" if include_purged else "deleted notes pending purge"
        self.stdout.write(self.style.SUCCESS(f"\nFound {len(notes)} {status_text}:"))
        self.stdout.write("-" * 100)
        
        for note in notes:
            purge_status = "PURGED" if note['is_purged'] else "PENDING"
            purge_style = self.style.ERROR if note['is_purged'] else self.style.WARNING
            self.stdout.write(
                f"ID: {note['id']} | Title: {note['title'][:50]}{'...' if len(note['title']) > 50 else ''}"
            )
            self.stdout.write(
                f"  Version: {note['version']} | Status: {purge_style(purge_status)}"
            )
            self.stdout.write(f"  Deleted at: {note['deleted_at']}")
            if note['purged_at']:
                self.stdout.write(f"  Purged at: {note['purged_at']}")
            self.stdout.write(
                f"  Revisions: {note['revisions_count']} | Conflicts: {note['conflicts_count']} | Pending: {note['pending_conflicts']}"
            )
            self.stdout.write("")

    def _handle_list_purged(self, workspace_identifier):
        from sync.models import PurgedNote
        
        queryset = PurgedNote.objects.select_related('workspace').order_by('-purged_at')
        
        if workspace_identifier:
            workspace = self._get_workspace(workspace_identifier)
            queryset = queryset.filter(workspace=workspace)
        
        notes = list(queryset[:100])
        
        if not notes:
            self.stdout.write(self.style.WARNING("No purged notes found in archive."))
            return

        self.stdout.write(self.style.SUCCESS(f"\nFound {len(notes)} purged notes in archive:"))
        self.stdout.write("-" * 100)
        
        for note in notes:
            self.stdout.write(
                f"Original ID: {note.original_note_id} | Title: {note.original_title[:50]}{'...' if len(note.original_title) > 50 else ''}"
            )
            self.stdout.write(f"  Workspace: {note.workspace.name}")
            self.stdout.write(f"  Version: {note.version}")
            self.stdout.write(f"  Deleted at: {note.deleted_at}")
            self.stdout.write(f"  Purged at: {note.purged_at}")
            self.stdout.write(
                f"  Revisions archived: {note.revision_count} | Conflicts: {note.conflict_count}"
            )
            self.stdout.write("")

    def _handle_purge(self, dry_run, retention_days, workspace_identifier, batch_size, skip_confirmation):
        workspace = self._get_workspace(workspace_identifier)
        purge_service = PurgeService(workspace=workspace)

        eligible_count = purge_service.count_notes_eligible_for_purge(retention_days=retention_days)
        
        if eligible_count == 0:
            self.stdout.write(self.style.SUCCESS("No notes eligible for purge."))
            return

        actual_retention_days = retention_days if retention_days is not None else purge_service._get_default_retention_days()
        
        if workspace:
            workspace_msg = f" in workspace '{workspace.name}'"
        else:
            workspace_msg = " across all workspaces"

        self.stdout.write(
            self.style.WARNING(
                f"Found {eligible_count} note(s) eligible for purge (deleted over {actual_retention_days} days ago){workspace_msg}."
            )
        )

        if dry_run:
            result = purge_service.purge_eligible_notes(
                retention_days=retention_days,
                batch_size=batch_size,
                dry_run=True
            )
            
            self.stdout.write(self.style.SUCCESS("\nDry run - Notes that would be purged:"))
            self.stdout.write("-" * 80)
            
            for note in result['eligible_notes']:
                self.stdout.write(
                    f"  ID: {note['id']} | Title: {note['title'][:40]}{'...' if len(note['title']) > 40 else ''}"
                )
                self.stdout.write(f"  Version: {note['version']} | Deleted at: {note['deleted_at']}")
                self.stdout.write("")
            
            self.stdout.write(
                self.style.SUCCESS(
                    f"\nDry run complete. {result['eligible_count']} note(s) would be purged."
                )
            )
            return

        if not skip_confirmation:
            confirm = input(
                f"\nAre you sure you want to purge {eligible_count} note(s)? This action:\n"
                f"  - Clears note content (title, content, tags)\n"
                f"  - Deletes all historical revisions\n"
                f"  - Archives metadata to PurgedNote table\n"
                f"  - Cannot be undone\n\n"
                f"Type 'yes' to continue: "
            )
            
            if confirm.lower() != 'yes':
                self.stdout.write(self.style.WARNING("Purge cancelled."))
                return

        self.stdout.write(self.style.SUCCESS("\nStarting purge..."))
        
        result = purge_service.purge_eligible_notes(
            retention_days=retention_days,
            batch_size=batch_size,
            purge_type='admin',
            triggered_by='management_command'
        )

        if result['success']:
            self.stdout.write(
                self.style.SUCCESS(
                    f"\nPurge completed successfully!"
                )
            )
        else:
            self.stdout.write(
                self.style.ERROR(
                    f"\nPurge completed with errors."
                )
            )

        self.stdout.write(f"  Purge Log ID: {result['purge_log_id']}")
        self.stdout.write(f"  Notes purged: {result['notes_purged']}")
        self.stdout.write(f"  Revisions deleted: {result['revisions_deleted']}")
        self.stdout.write(f"  Errors encountered: {result['errors_encountered']}")
        self.stdout.write(f"  Started at: {result['started_at']}")
        self.stdout.write(f"  Completed at: {result['completed_at']}")
