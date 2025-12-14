#!/usr/bin/env python
import os
import sys
import django
import json
from decimal import Decimal

# Configurar Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import Reservation, ReservationExtra
from apps.delegation.models import Delegation, Extra

def load_json_file(file_path):
    """Carga un archivo JSON"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        print(f"❌ Error: No se encontró el archivo {file_path}")
        return None
    except json.JSONDecodeError as e:
        print(f"❌ Error al leer JSON {file_path}: {e}")
        return None

def create_or_get_extra(extra_data, delegation):
    """Crea o obtiene un extra basándose en los datos del JSON"""
    try:
        # Intentar obtener el extra existente por nombre y delegación
        extra = Extra.objects.filter(
            delegation=delegation,
            nombre=extra_data['nombre']
        ).first()
        
        if extra:
            print(f"   ✅ Extra existente: {extra.nombre} (ID: {extra.id})")
            return extra
        
        # Crear nuevo extra
        extra = Extra.objects.create(
            delegation=delegation,
            nombre=extra_data['nombre'],
            descripcion=extra_data.get('descripcion', ''),
            precio=Decimal(str(extra_data.get('precio', '0')))
        )
        print(f"   ✨ Extra creado: {extra.nombre} (ID: {extra.id}) - Precio: {extra.precio}€")
        return extra
        
    except Exception as e:
        print(f"   ❌ Error creando extra {extra_data['nombre']}: {e}")
        return None

def associate_extra_to_reservation(reservation, extra, extra_pedido_data):
    """Asocia un extra a una reserva"""
    try:
        # Verificar si ya existe la asociación
        existing = ReservationExtra.objects.filter(
            reservation=reservation,
            extra=extra
        ).first()
        
        if existing:
            print(f"   ⚠️  Extra ya asociado: {extra.nombre} a reserva {reservation.id}")
            return existing
        
        # Crear la asociación
        reservation_extra = ReservationExtra.objects.create(
            reservation=reservation,
            extra=extra,
            nombre=extra_pedido_data.get('extra_nombre', extra.nombre),
            descripcion=extra.descripcion,
            precio=Decimal(str(extra_pedido_data.get('extra_precio', extra.precio)))
        )
        
        print(f"   ✅ Extra asociado: {extra.nombre} a reserva {reservation.id} - Precio: {reservation_extra.precio}€")
        return reservation_extra
        
    except Exception as e:
        print(f"   ❌ Error asociando extra {extra.nombre} a reserva {reservation.id}: {e}")
        return None

def import_extras(
    extras_file='apps/reservations/management/commands/extras.json',
    extras_pedido_file='apps/reservations/management/commands/extras_pedido.json'
):
    """Función principal para importar extras"""
    print("🚀 Iniciando importación de extras...")

    # Cargar archivos JSON
    print("\n📂 Cargando archivos JSON...")
    extras_data = load_json_file(extras_file)
    extras_pedido_data = load_json_file(extras_pedido_file)

    if not extras_data or not extras_pedido_data:
        print("❌ Error: No se pudieron cargar los archivos JSON")
        return

    print(f"   ✅ Cargados {len(extras_data)} extras base desde {extras_file}")
    print(f"   ✅ Cargados {len(extras_pedido_data)} extras de pedidos desde {extras_pedido_file}")

    # Crear mapeos
    extras_map = {extra['id']: extra for extra in extras_data}

    # Estadísticas
    stats = {
        'extras_creados': 0,
        'extras_existentes': 0,
        'asociaciones_creadas': 0,
        'asociaciones_existentes': 0,
        'reservas_no_encontradas': 0,
        'delegaciones_no_encontradas': 0,
        'reservas_modificadas': 0,
        'errores': 0
    }

    print(f"\n🔄 Procesando {len(extras_pedido_data)} extras de pedidos...")

    # Agrupar extras_pedido por id_pedido para limpiar y procesar en lote
    from collections import defaultdict
    pedidos_por_reserva = defaultdict(list)
    for extra_pedido in extras_pedido_data:
        id_pedido = extra_pedido.get('id_pedido')
        if id_pedido:
            pedidos_por_reserva[id_pedido].append(extra_pedido)

    for idx, (id_pedido, extras_pedido_list) in enumerate(pedidos_por_reserva.items(), 1):
        print(f"\n--- Procesando reserva {idx}/{len(pedidos_por_reserva)}: old_id={id_pedido} ---")
        try:
            reservation = Reservation.objects.get(old_id=id_pedido)
            print(f"   ✅ Reserva encontrada: ID={reservation.id}, Código={reservation.code}")
        except Reservation.DoesNotExist:
            print(f"   ❌ Reserva no encontrada con old_id={id_pedido}")
            stats['reservas_no_encontradas'] += 1
            continue
        except Exception as e:
            print(f"   ❌ Error buscando reserva: {e}")
            stats['errores'] += 1
            continue

        # Limpiar todos los extras asociados a la reserva
        asociados = ReservationExtra.objects.filter(reservation=reservation)
        total_extras = asociados.count()
        if total_extras > 0:
            asociados.delete()
            print(f"   🧹 Limpiados {total_extras} extras asociados")

        # Calcular el total de extras para esta reserva
        total_extras_price = Decimal('0.00')
        extras_asociados = []
        
        # Procesar los nuevos extras para esta reserva
        for extra_pedido in extras_pedido_list:
            id_extra = extra_pedido.get('id_extra')
            if not id_extra or id_extra not in extras_map:
                print(f"   ⚠️  Extra base no encontrado o id_extra inválido: {id_extra}")
                stats['errores'] += 1
                continue
            extra_base_data = extras_map[id_extra]
            if not reservation.vehicle or not reservation.vehicle.delegation:
                print(f"   ❌ Reserva sin vehículo o delegación")
                stats['delegaciones_no_encontradas'] += 1
                continue
            delegation = reservation.vehicle.delegation
            extra = create_or_get_extra(extra_base_data, delegation)
            if not extra:
                stats['errores'] += 1
                continue
            if extra.pk:
                stats['extras_existentes'] += 1
            else:
                stats['extras_creados'] += 1
            reservation_extra = associate_extra_to_reservation(reservation, extra, extra_pedido)
            if reservation_extra:
                stats['asociaciones_creadas'] += 1
                extra_price = Decimal(str(extra_pedido.get('extra_precio', extra.precio)))
                total_extras_price += extra_price
                extras_asociados.append(f"{extra.nombre}: {extra_price}€")
                print(f"   ✅ Extra asociado: {extra.nombre} - Precio: {extra_price}€")
            else:
                stats['errores'] += 1
        
        # Restar el total de extras del total_price de la reserva
        if total_extras_price > Decimal('0.00'):
            original_total = reservation.total_price
            reservation.total_price = max(Decimal('0.00'), reservation.total_price - total_extras_price)
            reservation.save()
            stats['reservas_modificadas'] += 1
            print(f"   💰 Total original: {original_total}€")
            print(f"   📉 Extras restados: {total_extras_price}€ ({', '.join(extras_asociados)})")
            print(f"   📋 Nuevo total de la reserva: {reservation.total_price}€")
        else:
            print(f"   📋 Total de la reserva sin cambios: {reservation.total_price}€ (sin extras)")

    # Mostrar estadísticas finales
    print(f"\n📊 RESUMEN FINAL:")
    print(f"   ✨ Extras creados: {stats['extras_creados']}")
    print(f"   ♻️  Extras existentes: {stats['extras_existentes']}")
    print(f"   🔗 Asociaciones creadas: {stats['asociaciones_creadas']}")
    print(f"   💰 Reservas modificadas (total_price ajustado): {stats['reservas_modificadas']}")
    print(f"   ❌ Reservas no encontradas: {stats['reservas_no_encontradas']}")
    print(f"   ❌ Delegaciones no encontradas: {stats['delegaciones_no_encontradas']}")
    print(f"   ❌ Errores: {stats['errores']}")
    total_procesados = sum(stats.values())
    print(f"   📈 Total procesados: {total_procesados}")
    print(f"\n🎉 Importación completada! Los extras han sido restados del total de alquiler.")

    return stats

if __name__ == "__main__":
    import_extras()