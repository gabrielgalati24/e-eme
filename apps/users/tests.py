from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.core import mail
from rest_framework.test import APITestCase
from rest_framework import status
from unittest.mock import patch

from apps.users.models import CustomUser
from apps.users.serializers import (
    CustomTokenObtainPairSerializer,
    PasswordSetupRequestSerializer,
    PasswordSetupConfirmSerializer
)


class PasswordSetupAPITestCase(APITestCase):
    """Tests para la API de configuración de contraseñas de usuarios migrados"""

    def setUp(self):
        """Configurar datos de prueba"""
        # Usuario migrado que necesita configurar contraseña
        self.migrated_user = CustomUser.objects.create_user(
            email='migrated@test.com',
            password='tempPassword123',
            first_name='Usuario',
            last_name='Migrado',
            is_old_user=True,
            password_is_migrated=False
        )
        
        # Usuario normal (no migrado)
        self.normal_user = CustomUser.objects.create_user(
            email='normal@test.com',
            password='normalPassword123',
            first_name='Usuario',
            last_name='Normal',
            is_old_user=False,
            password_is_migrated=True
        )
        
        # Usuario migrado que ya configuró contraseña
        self.migrated_configured_user = CustomUser.objects.create_user(
            email='configured@test.com',
            password='newPassword123',
            first_name='Usuario',
            last_name='Configurado',
            is_old_user=True,
            password_is_migrated=True
        )

    def test_login_migrated_user_sends_email(self):
        """Test que el login de usuario migrado envía email de configuración"""
        url = reverse('token_obtain_pair')
        data = {
            'email': 'migrated@test.com',
            'password': 'tempPassword123'
        }
        
        with patch('apps.users.serializers.send_mail') as mock_send_mail:
            response = self.client.post(url, data)
            
            # Verificar que no se autentica y devuelve error específico
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('password_setup_required', response.data)
            self.assertTrue(response.data['password_setup_required'])
            
            # Verificar que se envió el email
            mock_send_mail.assert_called_once()

    def test_login_migrated_user_wrong_password_still_sends_email(self):
        """Test que el login de usuario migrado envía email incluso con contraseña incorrecta"""
        url = reverse('token_obtain_pair')
        data = {
            'email': 'migrated@test.com',
            'password': 'contraseñaIncorrecta123'
        }
        
        with patch('apps.users.serializers.send_mail') as mock_send_mail:
            response = self.client.post(url, data)
            
            # Verificar que no se autentica y devuelve error específico
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('password_setup_required', response.data)
            self.assertTrue(response.data['password_setup_required'])
            
            # Verificar que se envió el email incluso con contraseña incorrecta
            mock_send_mail.assert_called_once()

    def test_login_normal_user_success(self):
        """Test que el login de usuario normal funciona correctamente"""
        url = reverse('token_obtain_pair')
        data = {
            'email': 'normal@test.com',
            'password': 'normalPassword123'
        }
        
        response = self.client.post(url, data)
        
        # Verificar que se autentica correctamente
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_login_migrated_configured_user_success(self):
        """Test que el login de usuario migrado configurado funciona correctamente"""
        url = reverse('token_obtain_pair')
        data = {
            'email': 'configured@test.com',
            'password': 'newPassword123'
        }
        
        response = self.client.post(url, data)
        
        # Verificar que se autentica correctamente
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)

    def test_password_setup_request_success(self):
        """Test exitoso de solicitud de configuración de contraseña"""
        url = reverse('password_setup_request')
        data = {'email': 'migrated@test.com'}
        
        with patch('apps.users.views.send_mail') as mock_send_mail:
            response = self.client.post(url, data)
            
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn('message', response.data)
            mock_send_mail.assert_called_once()

    def test_password_setup_request_normal_user_error(self):
        """Test que falla la solicitud para usuario normal"""
        url = reverse('password_setup_request')
        data = {'email': 'normal@test.com'}
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_password_setup_request_already_configured_error(self):
        """Test que falla la solicitud para usuario ya configurado"""
        url = reverse('password_setup_request')
        data = {'email': 'configured@test.com'}
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_password_setup_request_nonexistent_user_error(self):
        """Test que falla la solicitud para usuario inexistente"""
        url = reverse('password_setup_request')
        data = {'email': 'nonexistent@test.com'}
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_password_setup_status_valid_token(self):
        """Test de verificación de token válido"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        url = reverse('password_setup_status', kwargs={'uid': uid, 'token': token})
        response = self.client.get(url)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data['valid'])
        self.assertEqual(response.data['user_email'], 'migrated@test.com')

    def test_password_setup_status_invalid_token(self):
        """Test de verificación de token inválido"""
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        invalid_token = 'invalid-token'
        
        url = reverse('password_setup_status', kwargs={'uid': uid, 'token': invalid_token})
        response = self.client.get(url)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['valid'])

    def test_password_setup_status_already_configured(self):
        """Test de verificación de token para usuario ya configurado"""
        token = default_token_generator.make_token(self.migrated_configured_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_configured_user.pk))
        
        url = reverse('password_setup_status', kwargs={'uid': uid, 'token': token})
        response = self.client.get(url)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(response.data['valid'])

    def test_password_setup_confirm_success(self):
        """Test exitoso de confirmación de nueva contraseña"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'newSecurePassword123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('message', response.data)
        
        # Verificar que el usuario se actualizó correctamente
        self.migrated_user.refresh_from_db()
        self.assertTrue(self.migrated_user.password_is_migrated)
        self.assertTrue(self.migrated_user.check_password('newSecurePassword123'))

    def test_password_setup_confirm_password_mismatch(self):
        """Test que falla cuando las contraseñas no coinciden"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'differentPassword123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('confirm_password', response.data)

    def test_password_setup_confirm_short_password(self):
        """Test que falla cuando la contraseña es muy corta"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': token,
            'new_password': '123',
            'confirm_password': '123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('new_password', response.data)

    def test_password_setup_confirm_invalid_token(self):
        """Test que falla con token inválido"""
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': 'invalid-token',
            'new_password': 'newSecurePassword123',
            'confirm_password': 'newSecurePassword123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', response.data)

    def test_password_setup_confirm_already_configured(self):
        """Test que falla para usuario ya configurado"""
        token = default_token_generator.make_token(self.migrated_configured_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_configured_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'newSecurePassword123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', response.data)

    def test_password_setup_confirm_normal_user(self):
        """Test que falla para usuario normal (no migrado)"""
        normal_user = CustomUser.objects.create_user(
            email='normal2@test.com',
            password='normalPassword123',
            is_old_user=False,
            password_is_migrated=False  # Forzar este estado para el test
        )
        
        token = default_token_generator.make_token(normal_user)
        uid = urlsafe_base64_encode(force_bytes(normal_user.pk))
        
        url = reverse('password_setup_confirm')
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'newSecurePassword123'
        }
        
        response = self.client.post(url, data)
        
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('error', response.data)


class PasswordSetupSerializerTestCase(TestCase):
    """Tests para los serializers de configuración de contraseñas"""

    def setUp(self):
        """Configurar datos de prueba"""
        self.migrated_user = CustomUser.objects.create_user(
            email='migrated@test.com',
            password='tempPassword123',
            is_old_user=True,
            password_is_migrated=False
        )
        
        self.normal_user = CustomUser.objects.create_user(
            email='normal@test.com',
            password='normalPassword123',
            is_old_user=False,
            password_is_migrated=True
        )

    def test_password_setup_request_serializer_valid(self):
        """Test de serializer válido para solicitud de configuración"""
        serializer = PasswordSetupRequestSerializer(data={'email': 'migrated@test.com'})
        self.assertTrue(serializer.is_valid())

    def test_password_setup_request_serializer_invalid_user(self):
        """Test de serializer inválido para usuario normal"""
        serializer = PasswordSetupRequestSerializer(data={'email': 'normal@test.com'})
        self.assertFalse(serializer.is_valid())
        self.assertIn('email', serializer.errors)

    def test_password_setup_confirm_serializer_valid(self):
        """Test de serializer válido para confirmación"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'newSecurePassword123'
        }
        
        serializer = PasswordSetupConfirmSerializer(data=data)
        self.assertTrue(serializer.is_valid())

    def test_password_setup_confirm_serializer_password_mismatch(self):
        """Test de serializer inválido por contraseñas diferentes"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        data = {
            'uid': uid,
            'token': token,
            'new_password': 'newSecurePassword123',
            'confirm_password': 'differentPassword123'
        }
        
        serializer = PasswordSetupConfirmSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('confirm_password', serializer.errors)

    def test_password_setup_confirm_serializer_short_password(self):
        """Test de serializer inválido por contraseña muy corta"""
        token = default_token_generator.make_token(self.migrated_user)
        uid = urlsafe_base64_encode(force_bytes(self.migrated_user.pk))
        
        data = {
            'uid': uid,
            'token': token,
            'new_password': '123',
            'confirm_password': '123'
        }
        
        serializer = PasswordSetupConfirmSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        self.assertIn('new_password', serializer.errors)


class UserPermissionsTestCase(APITestCase):
    """Tests para verificar que super_admin tiene los mismos permisos que admin"""

    def setUp(self):
        """Configurar usuarios de prueba"""
        self.super_admin = CustomUser.objects.create_user(
            email='superadmin@test.com',
            password='password123',
            role=CustomUser.SUPER_ADMIN,
            first_name='Super',
            last_name='Admin'
        )
        
        self.admin = CustomUser.objects.create_user(
            email='admin@test.com',
            password='password123',
            role=CustomUser.ADMIN,
            first_name='Admin',
            last_name='User'
        )
        
        self.delegation_user = CustomUser.objects.create_user(
            email='delegation@test.com',
            password='password123',
            role=CustomUser.DELEGATION,
            first_name='Delegation',
            last_name='User'
        )
        
        self.customer = CustomUser.objects.create_user(
            email='customer@test.com',
            password='password123',
            role=CustomUser.CUSTOMER,
            first_name='Customer',
            last_name='User'
        )

    def test_super_admin_can_edit_permissions(self):
        """Test que super_admin puede editar permisos"""
        self.client.force_authenticate(user=self.super_admin)
        
        url = reverse('user-edit-permissions', kwargs={'pk': self.customer.pk})
        data = {
            'add_permissions': ['view_reservation'],
            'remove_permissions': []
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_admin_can_edit_permissions(self):
        """Test que admin puede editar permisos"""
        self.client.force_authenticate(user=self.admin)
        
        url = reverse('user-edit-permissions', kwargs={'pk': self.customer.pk})
        data = {
            'add_permissions': ['view_reservation'],
            'remove_permissions': []
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_customer_cannot_edit_permissions(self):
        """Test que customer no puede editar permisos"""
        self.client.force_authenticate(user=self.customer)
        
        url = reverse('user-edit-permissions', kwargs={'pk': self.delegation_user.pk})
        data = {
            'add_permissions': ['view_reservation'],
            'remove_permissions': []
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_delegation_cannot_edit_permissions(self):
        """Test que delegation no puede editar permisos"""
        self.client.force_authenticate(user=self.delegation_user)
        
        url = reverse('user-edit-permissions', kwargs={'pk': self.customer.pk})
        data = {
            'add_permissions': ['view_reservation'],
            'remove_permissions': []
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_can_create_users(self):
        """Test que super_admin puede crear usuarios"""
        self.client.force_authenticate(user=self.super_admin)
        
        url = reverse('user-list')
        data = {
            'email': 'newuser@test.com',
            'first_name': 'New',
            'last_name': 'User',
            'role': CustomUser.CUSTOMER
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_admin_can_create_users(self):
        """Test que admin puede crear usuarios"""
        self.client.force_authenticate(user=self.admin)
        
        url = reverse('user-list')
        data = {
            'email': 'newuser2@test.com',
            'first_name': 'New',
            'last_name': 'User2',
            'role': CustomUser.CUSTOMER
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_customer_cannot_create_users(self):
        """Test que customer no puede crear usuarios"""
        self.client.force_authenticate(user=self.customer)
        
        url = reverse('user-list')
        data = {
            'email': 'newuser3@test.com',
            'first_name': 'New',
            'last_name': 'User3',
            'role': CustomUser.CUSTOMER
        }
        
        response = self.client.post(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_can_delete_users(self):
        """Test que super_admin puede eliminar usuarios"""
        self.client.force_authenticate(user=self.super_admin)
        
        url = reverse('user-detail', kwargs={'pk': self.customer.pk})
        response = self.client.delete(url)
        
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_admin_can_delete_users(self):
        """Test que admin puede eliminar usuarios"""
        # Crear un usuario temporal para eliminarlo
        temp_user = CustomUser.objects.create_user(
            email='temp@test.com',
            password='password123',
            role=CustomUser.CUSTOMER
        )
        
        self.client.force_authenticate(user=self.admin)
        
        url = reverse('user-detail', kwargs={'pk': temp_user.pk})
        response = self.client.delete(url)
        
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

    def test_customer_cannot_delete_users(self):
        """Test que customer no puede eliminar usuarios"""
        self.client.force_authenticate(user=self.customer)
        
        url = reverse('user-detail', kwargs={'pk': self.delegation_user.pk})
        response = self.client.delete(url)
        
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_user_can_update_own_profile(self):
        """Test que cualquier usuario puede actualizar su propio perfil"""
        self.client.force_authenticate(user=self.customer)
        
        url = reverse('user-detail', kwargs={'pk': self.customer.pk})
        data = {
            'first_name': 'Updated',
            'last_name': 'Name'
        }
        
        response = self.client.patch(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_customer_cannot_update_others_profile(self):
        """Test que customer no puede actualizar perfiles de otros"""
        self.client.force_authenticate(user=self.customer)
        
        url = reverse('user-detail', kwargs={'pk': self.delegation_user.pk})
        data = {
            'first_name': 'Hacked',
            'last_name': 'Name'
        }
        
        response = self.client.patch(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_super_admin_can_update_others_profile(self):
        """Test que super_admin puede actualizar perfiles de otros"""
        self.client.force_authenticate(user=self.super_admin)
        
        url = reverse('user-detail', kwargs={'pk': self.customer.pk})
        data = {
            'first_name': 'Updated',
            'last_name': 'ByAdmin'
        }
        
        response = self.client.patch(url, data, format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class CustomTokenObtainPairSerializerTestCase(TestCase):
    """Tests para el serializer de token personalizado"""

    def setUp(self):
        """Configurar datos de prueba"""
        self.migrated_user = CustomUser.objects.create_user(
            email='migrated@test.com',
            password='tempPassword123',
            is_old_user=True,
            password_is_migrated=False
        )
        
        self.normal_user = CustomUser.objects.create_user(
            email='normal@test.com',
            password='normalPassword123',
            is_old_user=False,
            password_is_migrated=True
        )

    @patch('apps.users.serializers.send_mail')
    def test_migrated_user_login_sends_email(self, mock_send_mail):
        """Test que el login de usuario migrado envía email"""
        data = {
            'email': 'migrated@test.com',
            'password': 'tempPassword123'
        }
        
        serializer = CustomTokenObtainPairSerializer(data=data)
        
        with self.assertRaises(Exception):  # Debe lanzar ValidationError
            serializer.is_valid(raise_exception=True)
        
        # Verificar que se envió el email
        mock_send_mail.assert_called_once()

    @patch('apps.users.serializers.send_mail')
    def test_migrated_user_login_wrong_password_still_sends_email(self, mock_send_mail):
        """Test que el login de usuario migrado envía email incluso con contraseña incorrecta"""
        data = {
            'email': 'migrated@test.com',
            'password': 'contraseñaIncorrecta'
        }
        
        serializer = CustomTokenObtainPairSerializer(data=data)
        
        with self.assertRaises(Exception):  # Debe lanzar ValidationError
            serializer.is_valid(raise_exception=True)
        
        # Verificar que se envió el email incluso con contraseña incorrecta
        mock_send_mail.assert_called_once()

    def test_normal_user_login_success(self):
        """Test que el login de usuario normal funciona"""
        data = {
            'email': 'normal@test.com',
            'password': 'normalPassword123'
        }
        
        serializer = CustomTokenObtainPairSerializer(data=data)
        self.assertTrue(serializer.is_valid())
        
        validated_data = serializer.validated_data
        self.assertIn('access', validated_data)
        self.assertIn('refresh', validated_data)
        self.assertEqual(validated_data['role'], 'customer')

    def test_wrong_password_fails(self):
        """Test que falla con contraseña incorrecta"""
        data = {
            'email': 'normal@test.com',
            'password': 'wrongPassword'
        }
        
        serializer = CustomTokenObtainPairSerializer(data=data)
        self.assertFalse(serializer.is_valid())

    def test_nonexistent_user_fails(self):
        """Test que falla con usuario inexistente"""
        data = {
            'email': 'nonexistent@test.com',
            'password': 'somePassword'
        }
        
        serializer = CustomTokenObtainPairSerializer(data=data)
        self.assertFalse(serializer.is_valid())
