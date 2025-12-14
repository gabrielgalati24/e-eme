import json
import re
import os
import sys

def clean_html_string(html_str):
    """Limpia y arregla una cadena HTML para que sea compatible con JSON."""
    if not isinstance(html_str, str):
        return html_str
        
    html_str = html_str.replace(r'\\"', '__TEMP_ESCAPED_QUOTE__') 
    html_str = html_str.replace(r'"', r'\\"')                  
    html_str = html_str.replace('__TEMP_ESCAPED_QUOTE__', r'\\"') 

    html_str = html_str.replace(r'\\\\', '__TEMP_ESCAPED_BACKSLASH__') 
    html_str = html_str.replace(r'\\', r'\\\\')                       
    html_str = html_str.replace('__TEMP_ESCAPED_BACKSLASH__', r'\\\\') 
    
    html_str = html_str.replace(r'\\r\\n', r'\\n') 
    html_str = html_str.replace(r'\\r', r'\\n')   
    html_str = html_str.replace('\r\n', r'\\n') 
    html_str = html_str.replace('\r', r'\\n')   
    html_str = html_str.replace('\n', r'\\n')   
    
    return html_str

def clean_json_keys(content):
    """Limpia nombres de claves JSON."""
    # Corrige "keyname, ": -> "keyname":
    content = re.sub(r'\"([a-zA-Z0-9_ \-\(\)]+?)\s*,\s*\"(\s*:\s*)', r'"\1"\2', content)
    # Corrige " keyname " : -> "keyname":
    content = re.sub(r'\"\s*([a-zA-Z0-9_\-\(\)]+?)\s*\"(\s*:\s*)', r'"\1"\2', content)
    return content

def normalize_line_endings_for_structure(content):
    content = content.replace('\r\n', '\n').replace('\r', '\n') 
    lines = [line for line in content.split('\n')]
    return '\n'.join(lines)


def fix_json_structure(content):
    content = normalize_line_endings_for_structure(content)
    content = content.strip()

    # Limpieza de comas y espacios
    content = re.sub(r'\s*,\s*', ',', content) # Comas con espacios alrededor -> ,
    content = re.sub(r',,', ',', content)     # Doble coma -> coma simple (repetir por si hay más)
    content = re.sub(r',,', ',', content)
    content = re.sub(r'\s*:\s*', ':', content)  # Espacios alrededor de : -> :
    
    if content.count('{') > 0 and not content.startswith('[') and not content.startswith('{'):
        # Si no empieza con { ni con [, pero tiene objetos, es probable que sea un fragmento.
        # Intentar deducir si es un solo objeto o una lista.
        # Esta es una heurística y puede no ser perfecta.
        if content.count('}') == 1 and content.count('{') == 1 and content.endswith('}'):
             pass # Probablemente un solo objeto que no necesita ser envuelto.
        else: # Más de un objeto, o estructura incierta, intentar envolver en array.
            content = '[' + content 

    if content.startswith('{') and content.endswith('}'):
         if content.count('}\s*,\s*{') > 0 or (content.count('}') > 1 and content.count('{') > 1 and content.find('}') < content.rfind('{')):
              if not content.startswith('['): content = '[' + content
              if not content.endswith(']'): content = content + ']'
    elif content.count('{') > 0: # Si hay objetos, asegurar que esté envuelto si no es un solo objeto.
        if not content.startswith('[') and not (content.startswith('{') and content.endswith('}')):
            content = '[' + content
        if not content.endswith(']') and not (content.startswith('{') and content.endswith('}')):
            content = content + ']'
    
    # Si después de esto, todavía no es un objeto ni un array válido, intentar forzar a array.
    if content and not (content.startswith('[') and content.endswith(']')) and not (content.startswith('{') and content.endswith('}')):
        if content.startswith('{') and not content.endswith('}'): # Obj abierto, sin cerrar
            content += '}'
        if content.endswith('}') and not content.startswith('{'): # Obj cerrado, sin abrir (menos probable)
             pass # No hacer nada aquí, puede ser un fragmento
        # Para otros casos, intentar envolver en array si hay contenido
        if not content.startswith('['): content = '[' + content
        if not content.endswith(']'): content = content + ']'

    open_braces = content.count('{')
    close_braces = content.count('}')
    while close_braces < open_braces:
        content += '}'
        close_braces += 1
    
    open_brackets = content.count('[')
    close_brackets = content.count(']')
    while close_brackets < open_brackets:
        content += ']'
        close_brackets += 1
        
    return content

def add_missing_commas_between_kv_pairs(content):
    # VALOR: Puede ser string, número, boolean, null, objeto o array.
    # CLAVE: Siempre es un string entrecomillado.

    # Regex para un valor de string JSON: Captura ("...")
    # Contenido: comillas escapadas \\" o cualquier cosa que no sea comilla ni barra invertida [^\"\\]
    regex_json_string_value = r'(\"(\\\"|[^\"\\])*?\")' # Usando grupo de captura normal

    # Regex para otros valores primitivos JSON
    regex_json_number_value = r'(-?\\b\\d+(?:\\.\\d+)?(?:[eE][+-]?\\d+)?\\b)'
    regex_json_boolean_value = r'(\\btrue\\b|\\bfalse\\b)'
    regex_json_null_value = r'(\\bnull\\b)'

    # Regex para un bracket de cierre de objeto o array
    regex_closing_brace = r'(\\})'
    regex_closing_bracket = r'(\\])'

    # Regex para una clave JSON seguida de dos puntos: Captura ("key"): (el grupo solo captura "key")
    # Contenido de la clave: comillas escapadas \\" o cualquier cosa que no sea comilla ni barra invertida [^\"\\]
    regex_json_key_colon = r'(\"(\\\"|[^\"\\])*?\"):' # Usando grupo de captura normal para la clave
    
    # Patrones completos para buscar "<valor><espacio_opcional><clave_con_dos_puntos>"
    # El reemplazo es: <valor>,<clave_con_dos_puntos>

    # Caso 1: "string_value" "next_key":
    # m.group(1) es el valor completo (ej. "valor string")
    # m.group(4) es la clave con dos puntos (ej. "clave": )
    content = re.sub(
        f'({regex_json_string_value})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}', # group(1) es regex_json_string_value, group(4) es regex_json_key_colon
        content
    )

    # Caso 2: number "next_key":
    content = re.sub(
        f'({regex_json_number_value})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}',
        content
    )
    # Caso 3: boolean "next_key":
    content = re.sub(
        f'({regex_json_boolean_value})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}',
        content
    )
    # Caso 4: null "next_key":
    content = re.sub(
        f'({regex_json_null_value})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}',
        content
    )
    # Caso 5: ] "next_key": (array como valor)
    content = re.sub(
        f'({regex_closing_bracket})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}',
        content
    )
    # Caso 6: } "next_key": (objeto como valor)
    content = re.sub(
        f'({regex_closing_brace})(\\s*)({regex_json_key_colon})',
        lambda m: f'{m.group(1)},{m.group(4)}',
        content
    )
    return content

def clean_specific_field_value_formats(content):
    content = re.sub(r'width=\\\\\\",\s*(\d+%)\\\\\\"', r'width=\\\\\\"\1\\\\\\"', content)
    content = re.sub(r'frameborder=\\\\\\",\s*(\d+)\\\\\\"', r'frameborder=\\\\\\"\1\\\\\\"', content)

    for _ in range(5): 
        prev_content = content
        content = re.sub(r'(\":\s*\")\s*,?\s*([^,\"\\]*(?:\\.[^,\"\\]*)*[^,\"\s\\])\s*,?\s*(\")', 
                         lambda m: f'{m.group(1)}{m.group(2).strip()}{m.group(3)}', 
                         content, flags=re.IGNORECASE) 
        content = re.sub(r'(\":\s*\")\s*,\s*?(.*?)\s*?,\s*(\")', lambda m: f'{m.group(1)}{m.group(2).strip().strip(",").strip()}{m.group(3)}', content)
        content = re.sub(r'\"(\s*,\s*)?((?:\\\"|[^"])+?)(\s*,\s*)?\"', lambda m: f'\"{m.group(2).strip().strip(",").strip()}\"', content)

        if content == prev_content:
            break
    return content

def clean_json_object_recursively(obj):
    if isinstance(obj, dict):
        return {k: clean_json_object_recursively(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [clean_json_object_recursively(item) for item in obj]
    elif isinstance(obj, str):
        return clean_html_string(obj)
    else:
        return obj

def fix_json_file(input_file_path, output_file_path):
    print(f"--- Iniciando script avanzado de limpieza de JSON para '{input_file_path}' ---")
    
    try:
        with open(input_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except Exception as e:
        print(f"Error crítico: No se pudo leer el archivo de entrada '{input_file_path}': {e}")
        return False

    original_content_for_fallback = content

    try:
        print("Fase 0: Limpiando nombres de clave JSON...")
        content = clean_json_keys(content)

        print("Fase 1: Normalizando estructura JSON básica...")
        # Iterar la normalización estructural y adición de comas unas pocas veces
        for i in range(3):
            print(f"  Iteración de estructura y comas {i+1}/3")
            prev_content_struct = content
            content = fix_json_structure(content)
            
            print("  Fase 2 (dentro de la iteración de estructura): Añadiendo comas faltantes...")
            for j in range(5): 
                prev_iter_content_comma = content
                content = add_missing_commas_between_kv_pairs(content)
                if content == prev_iter_content_comma:
                    print(f"    Convergencia en adición de comas (sub-iteración {j+1}).")
                    break
            if content == prev_content_struct:
                print("  Convergencia en estructura y comas principales.")
                break

        print("Fase 3: Limpiando formatos de valores de campo (iterativo)...")
        for i in range(5): 
            prev_iter_content_value = content
            content = clean_specific_field_value_formats(content)
            if content == prev_iter_content_value:
                print(f"  Convergencia en limpieza de valores después de {i+1} iteraciones.")
                break
            if i == 4: print("  Advertencia: Limpieza de valores no convergió tras 5 iteraciones.")
        
        print("Fase 4: Eliminando comas finales antes de '}' o ']'...")
        content = re.sub(r',\s*([}\]])', r'\1', content) 
        content = re.sub(r',\s*([}\]])', r'\1', content) 

        print("Fase 5: Intentando parsear el JSON después de las correcciones...")
        data = json.loads(content)
        print("  Éxito: JSON parseado correctamente después de las correcciones automáticas.")

    except json.JSONDecodeError as e:
        print(f"Error persistente después de las correcciones automáticas (Fases 0-4):")
        print(f"  Mensaje: {e.msg}")
        print(f"  Línea: {e.lineno}, Columna: {e.colno} (Carácter: {e.pos})")
        
        start_err_idx = max(0, e.pos - 100) # Aumentar contexto
        end_err_idx = min(len(content), e.pos + 100)
        error_snippet = content[start_err_idx:end_err_idx]
        pointer_char_in_snippet = e.pos - start_err_idx
        
        print(f"  Fragmento cercano al error (en el contenido procesado):")
        # Imprimir el snippet línea por línea para mejor legibilidad si contiene saltos de línea
        snippet_lines = error_snippet.split('\n')
        for k, line_snip in enumerate(snippet_lines):
            print(f"    {line_snip}")
            # Intentar encontrar la línea del error para el puntero (aproximado)
            # Esta lógica del puntero puede ser imprecisa con múltiples líneas en el snippet
            if k == len(snippet_lines) // 2: # Poner el puntero cerca del medio del snippet
                 current_len = sum(len(s_line) + 1 for s_line in snippet_lines[:k]) # +1 for \n
                 # Ajustar pointer_char_in_snippet si el error no está en la primera línea del snippet
                 # Esta parte es heurística y puede no ser perfecta.
                 adjusted_pointer = pointer_char_in_snippet - current_len
                 if adjusted_pointer >=0 and adjusted_pointer < len(line_snip):
                    print(f"    {' ' * adjusted_pointer}^ ERROR AQUÍ")
                 elif k == len(snippet_lines)-1 and pointer_char_in_snippet >= current_len: # Si es la última línea y el puntero cae aquí
                    print(f"    {' ' * (pointer_char_in_snippet - current_len)}^ ERROR AQUÍ (aprox. en esta línea)")

        if not snippet_lines or (len(snippet_lines) == 1 and ' ' * pointer_char_in_snippet + "^ ERROR AQUÍ" not in snippet_lines[0]):
            # Fallback si el puntero multilínea no funcionó bien
            print(f"  (Intento de puntero en una línea) {error_snippet}")
            print(f"  {' ' * pointer_char_in_snippet}^ ERROR AQUÍ")


        partial_fix_path = output_file_path + ".partial_fix_failed_parse"
        try:
            with open(partial_fix_path, 'w', encoding='utf-8') as f_partial:
                f_partial.write(content) 
            print(f"  Se guardó una versión parcialmente reparada (que falló el parseo) en '{partial_fix_path}'.")
        except Exception as e_write:
            print(f"  No se pudo guardar el archivo de reparación parcial: {e_write}")
        return False 

    except Exception as e_general: 
        print(f"Error general inesperado durante las fases de corrección: {e_general}")
        failed_path = output_file_path + ".catastrophic_failure_content"
        try:
            with open(failed_path, 'w', encoding='utf-8') as f_fail:
                f_fail.write(original_content_for_fallback)
            print(f"  Se guardó el contenido problemático en '{failed_path}'.")
        except Exception as e_write_cat:
            print(f"  No se pudo guardar el archivo de fallo catastrófico: {e_write_cat}")
        return False


    print("Fase Final: Limpiando contenido HTML y otros campos anidados en datos Python...")
    try:
        cleaned_data = clean_json_object_recursively(data)
        print("  Limpieza profunda de datos Python completada.")
    except Exception as e_clean_obj:
        print(f"Error durante la limpieza profunda de objetos Python: {e_clean_obj}")
        cleaned_data = data 
        print("  Advertencia: Se usará data sin limpieza profunda de objetos debido a error.")


    try:
        with open(output_file_path, 'w', encoding='utf-8') as f_out:
            json.dump(cleaned_data, f_out, ensure_ascii=False, indent=2)
        print(f"--- Archivo JSON limpiado y guardado exitosamente en '{output_file_path}' ---")
        return True
    except Exception as e_dump:
        print(f"Error crítico al guardar el JSON final limpio en '{output_file_path}': {e_dump}")
        backup_path = output_file_path + ".final_dump_failed"
        try:
            with open(backup_path, 'w', encoding='utf-8') as f_backup:
                if 'data' in locals() and data is not None:
                    json.dump(data, f_backup, ensure_ascii=False, indent=2) 
                    print(f"  Se guardó una versión de respaldo (pre-limpieza profunda) en '{backup_path}'.")
                else:
                    f_backup.write(str(cleaned_data)) 
                    print(f"  Se guardó una representación string de los datos en '{backup_path}'.")

        except Exception as e_backup_write:
             print(f"  No se pudo guardar el archivo de respaldo final: {e_backup_write}")
        return False

if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_file = os.path.join(script_dir, "delegaciones.json")
    output_file = os.path.join(script_dir, "delegaciones_cleaned.json")
    
    if not os.path.exists(input_file):
        print(f"Error: El archivo de entrada '{input_file}' no se encuentra.")
        sys.exit(1)

    success = fix_json_file(input_file, output_file)
    
    if success:
        print("--- Proceso de limpieza de JSON completado exitosamente. ---")
    else:
        print("--- Proceso de limpieza de JSON finalizado con errores. ---")
        print("--- Revisa los archivos '.partial_fix_failed_parse' o '.catastrophic_failure_content' o '.final_dump_failed' para más detalles. ---")
        sys.exit(1) 