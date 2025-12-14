# # myapp/signals.py

# from django.db.models.signals import post_save
# from django.dispatch import receiver
# from .models import CustomUser, Delegation

# @receiver(post_save, sender=CustomUser)
# def create_delegation_for_user(sender, instance, created, **kwargs):
#     if created and instance.role == CustomUser.DELEGATION:
#         Delegation.objects.create(contact_person=instance, name=f"Delegación de {instance.first_name}")
