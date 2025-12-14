import logging
from rest_framework.views import exception_handler
from rest_framework.response import Response
from rest_framework import status
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework.exceptions import ValidationError as DRFValidationError

# Diccionario de traducciones para mensajes de error comunes
ERROR_MESSAGES = {
    'Ensure that there are no more than 3 digits before the decimal point.': 
        'Asegúrese de que no hay más de 3 dígitos antes del punto decimal.',
    'Ensure that there are no more than 5 digits in total.': 
        'Asegúrese de que no hay más de 5 dígitos en total.',
    'Ensure that there are no more than 2 decimal places.': 
        'Asegúrese de que no hay más de 2 dígitos decimales.',
    'A valid integer is required.': 
        'Se requiere un número entero válido.',
    'A valid number is required.': 
        'Se requiere un número válido.',
    'This field is required.': 
        'Este campo es obligatorio.',
    'This field may not be blank.': 
        'Este campo no puede estar vacío.',
    'Enter a valid email address.': 
        'Introduzca una dirección de correo electrónico válida.',
    'Enter a valid URL.': 
        'Introduzca una URL válida.',
    'This field may not be null.': 
        'Este campo no puede ser nulo.',
    # Añadir más traducciones según sea necesario
}

def translate_error_message(message):
    """
    Traduce un mensaje de error del inglés al español si existe en el diccionario.
    """
    # Si message es un diccionario, devolverlo sin cambios
    if isinstance(message, dict):
        return message
    # Si es un tipo primitivo que puede ser clave de diccionario, intentar traducirlo
    return ERROR_MESSAGES.get(message, message)

def custom_exception_handler(exc, context):
    """
    Manejador personalizado de excepciones para mejorar la presentación de errores.
    Convierte los errores de validación de Django a formato REST Framework.
    """
    if isinstance(exc, DjangoValidationError):
        if hasattr(exc, 'message_dict'):
            # Si el error tiene un diccionario de mensajes, usamos eso
            data = exc.message_dict
        elif hasattr(exc, 'message'):
            # Si solo tiene un mensaje, lo ponemos en no_field_errors
            data = {'non_field_errors': [exc.message]}
        else:
            # Si es una lista de errores
            data = {'non_field_errors': exc.messages}
        
        exc = DRFValidationError(detail=data)
    
    # Llamamos al manejador de excepciones por defecto
    response = exception_handler(exc, context)
    
    # Si hay una respuesta, está bien
    if response is not None:
        return response
    
    # Manejo personalizado para errores adicionales
    if isinstance(exc, Http404):
        return Response(
            {'detail': 'No encontrado.'},
            status=status.HTTP_404_NOT_FOUND
        )
    
    # Para otros errores no manejados, registrar el traceback y devolver un error 500
    logging.exception("Unhandled exception caught by custom_exception_handler")
    return Response(
        {'error': 'Error interno del servidor'},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR
    ) 