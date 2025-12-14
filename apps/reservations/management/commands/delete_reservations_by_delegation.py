from django.core.management.base import BaseCommand, CommandError
from apps.reservations.models import Reservation
from apps.delegation.models import Delegation
from django.db import transaction

class Command(BaseCommand):
    help = 'Deletes all reservations for a specific delegation.'

    def add_arguments(self, parser):
        parser.add_argument('delegation_id', type=int, help='The ID of the delegation whose reservations are to be deleted.')
        parser.add_argument(
            '--commit',
            action='store_true',
            help='Actually perform the deletion. Without this flag, it will only count the reservations.',
        )

    def handle(self, *args, **options):
        delegation_id = options['delegation_id']
        commit = options['commit']

        try:
            delegation = Delegation.objects.get(pk=delegation_id)
        except Delegation.DoesNotExist:
            raise CommandError(f'Delegation with id "{delegation_id}" does not exist.')

        self.stdout.write(f'Finding reservations for delegation: {delegation.name} (ID: {delegation_id})')

        reservations_to_delete = Reservation.objects.filter(vehicle__delegation_id=delegation_id)
        
        count = reservations_to_delete.count()

        if count == 0:
            self.stdout.write(self.style.SUCCESS(f'No reservations found for delegation "{delegation.name}".'))
            return

        self.stdout.write(self.style.WARNING(f'Found {count} reservation(s) to delete for delegation "{delegation.name}".'))

        if commit:
            try:
                with transaction.atomic():
                    reservations_to_delete.delete()
                self.stdout.write(self.style.SUCCESS(f'Successfully deleted {count} reservation(s) for delegation "{delegation.name}".'))
            except Exception as e:
                raise CommandError(f'An error occurred during deletion: {e}')
        else:
            self.stdout.write(self.style.NOTICE('This was a dry run. Use the --commit flag to perform the deletion.')) 