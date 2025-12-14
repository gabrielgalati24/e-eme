#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod
from apps.delegation.models import Delegation

def diagnose_new_problems():
    """
    Diagnostica los nuevos problemas detectados en el sistema.
    """
    
    print("🚨 === DIAGNÓSTICO DE NUEVOS PROBLEMAS ===")
    
    # 1. Verificar superposición 16-19 julio
    print("\n1️⃣ NUEVA SUPERPOSICIÓN (16-19 JULIO):")
    july_16_19_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__lte='2025-07-19',
        end_date__gte='2025-07-16'
    ).order_by('start_date')
    
    if july_16_19_periods.count() > 1:
        print(f"❌ SUPERPOSICIÓN DETECTADA - {july_16_19_periods.count()} períodos:")
        for period in july_16_19_periods:
            days = (period.end_date - period.start_date).days + 1
            print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date}, {days} días)")
    else:
        print("✅ No hay superposición en 16-19 julio")
    
    # 2. Verificar duplicados en Madrid
    print("\n2️⃣ DUPLICADOS EN MADRID:")
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if madrid:
        madrid_periods = SeasonPeriod.objects.filter(delegation=madrid)
        print(f"Madrid (ID {madrid.id}) tiene {madrid_periods.count()} períodos:")
        
        # Agrupar por fechas y temporada para detectar duplicados
        period_groups = {}
        for period in madrid_periods:
            key = f"{period.start_date}_{period.end_date}_{period.season_type}"
            if key not in period_groups:
                period_groups[key] = []
            period_groups[key].append(period)
        
        for key, periods in period_groups.items():
            if len(periods) > 1:
                print(f"❌ DUPLICADO DETECTADO ({len(periods)} períodos idénticos):")
                for period in periods:
                    print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
            else:
                period = periods[0]
                print(f"✅ ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    else:
        print("❌ No se encontró Madrid")
    
    # 3. Verificar todos los períodos problemáticos
    print("\n3️⃣ TODOS LOS PERÍODOS PROBLEMÁTICOS:")
    
    # IDs específicos mencionados
    problematic_ids = [112, 123, 124, 125, 126]
    for pid in problematic_ids:
        period = SeasonPeriod.objects.filter(id=pid).first()
        if period:
            delegation_name = period.delegation.name if period.delegation else "GLOBAL"
            print(f"  ID {pid}: {delegation_name} - {period.season_type} ({period.start_date} a {period.end_date})")
        else:
            print(f"  ID {pid}: NO ENCONTRADO")
    
    # 4. Sugerir correcciones
    print("\n💡 CORRECCIONES NECESARIAS:")
    print("1. Eliminar período ID 126 (superposición 16-19 julio)")
    print("2. Eliminar uno de los duplicados de Madrid (ID 123 o 124)")
    print("3. Verificar filtrado del endpoint seasons")

if __name__ == "__main__":
    diagnose_new_problems() 