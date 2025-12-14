from django.test import TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APITestCase, APIClient
from rest_framework import status
import uuid
import tempfile
from PIL import Image
import io
import os
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta

from .models import Reservation
from apps.products.models import Vehicle
from apps.delegation.models import Delegation

User = get_user_model()


def get_test_image():
    """Crea una imagen de prueba en memoria."""
    file = io.BytesIO()
    image = Image.new('RGB', (100, 100), color='red')
    image.save(file, 'png')
    file.name = f'{uuid.uuid4()}.png'
    file.seek(0)
    return file


class DocumentImageUploadTests(APITestCase):
    """
    Test para subir imágenes de documentos (DNI y carnet de conducir) por ambas caras.
    """
    def setUp(self):
        # Crear usuario administrador
        self.admin_user = User.objects.create_user(
            email='admin@example.com',
            password='adminpassword',
            role='admin',
            is_staff=True
        )
        
        # Crear delegación
        self.delegation = Delegation.objects.create(
            name='Test Delegation',
            description='Test description',
            location='Test location',
            email='delegation@example.com'
        )
        
        # Crear vehículo
        self.vehicle = Vehicle.objects.create(
            vehicle_type='rental',
            delegation=self.delegation,
            vehicle_model='Test Model',
            engine_power='100',
            license_plate='TEST123',
            capacity_sleep=4,
            capacity_eat=4,
            capacity_travel=4,
            reduced_season_min_days=2,
            reduced_season_price=100.00,
            low_season_min_days=2,
            low_season_price=150.00,
            mid_season_min_days=3,
            mid_season_price=200.00,
            high_season_min_days=4,
            high_season_price=250.00,
            kitchen_stove_burners=2,
            fridge_capacity=80,
            water_heater='Test',
            heating_system='Test',
            sockets_12v=2,
            usb_ports=2,
            sockets_220v=2,
            length=6.00,
            width=2.00,
            height=2.50,
            gross_weight=3500,
            bed_sheets=4,
            kitchen_cloths=2,
            pans=2,
            pots=2,
            plates=4,
            glasses=4,
            cutlery=4,
            knives=2,
            fresh_water_capacity=100,
            grey_water_capacity=100,
            wc_capacity=50
        )
        
        # Configurar cliente API y autenticar
        self.client = APIClient()
        self.client.force_authenticate(user=self.admin_user)
        
        # Generar fechas para la reserva (desde mañana por 5 días)
        tomorrow = timezone.now().date() + timedelta(days=1)
        self.start_date = tomorrow
        self.end_date = tomorrow + timedelta(days=5)
        
    def test_upload_all_document_images(self):
        """Test para subir todas las imágenes de documentos a la vez."""
        url = reverse('reservation-list')
        
        # Generar imágenes de prueba
        dni_front = get_test_image()
        dni_back = get_test_image()
        license_front = get_test_image()
        license_back = get_test_image()
        
        # Preparar los datos para la solicitud
        data = {
            'vehicle_id': self.vehicle.id,
            'start_date': self.start_date,
            'end_date': self.end_date,
            'status': 'prerreserva',
            'name_conductor': 'Test Driver',
            'dni_conductor': '12345678Z',
            'dni_front_image': dni_front,
            'dni_back_image': dni_back,
            'license_front_image': license_front,
            'license_back_image': license_back
        }
        
        # Enviar solicitud
        response = self.client.post(url, data, format='multipart')
        
        # Verificar respuesta
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        
        # Verificar que se guardaron las URLs de las imágenes
        reservation = Reservation.objects.get(id=response.data['id'])
        self.assertIsNotNone(reservation.dni_front_image_url)
        self.assertIsNotNone(reservation.dni_back_image_url)
        self.assertIsNotNone(reservation.license_front_image_url)
        self.assertIsNotNone(reservation.license_back_image_url)
        
        # Verificar que se marcó datos_cliente_enviados como True
        self.assertTrue(reservation.datos_cliente_enviados)
    
    def test_update_document_images(self):
        """Test para actualizar las imágenes de documentos de una reserva existente."""
        # Crear una reserva primero
        reservation = Reservation.objects.create(
            user=self.admin_user,
            vehicle=self.vehicle,
            start_date=self.start_date,
            end_date=self.end_date,
            status='prerreserva',
            name_conductor='Test Driver',
            dni_conductor='12345678Z'
        )
        
        url = reverse('reservation-detail', args=[reservation.id])
        
        # Generar nuevas imágenes
        new_dni_front = get_test_image()
        new_dni_back = get_test_image()
        
        # Preparar los datos para la actualización
        data = {
            'dni_front_image': new_dni_front,
            'dni_back_image': new_dni_back
        }
        
        # Enviar solicitud
        response = self.client.patch(url, data, format='multipart')
        
        # Verificar respuesta
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Verificar que se actualizaron las URLs de las imágenes
        reservation.refresh_from_db()
        self.assertIsNotNone(reservation.dni_front_image_url)
        self.assertIsNotNone(reservation.dni_back_image_url)
