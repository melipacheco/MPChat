# Cliente PMChat

Cliente grafico en Python para usar el servidor PMChat implementado en `servidor.c`.

**Materia:** IF019 - Redes y Transmision de Datos  
**Alumno:** Melisa Pacheco  
**Año:** 2026

---

# Descripcion

El cliente permite conectarse al servidor de chat, ver usuarios en linea, abrir conversaciones privadas y transferir archivos.

Funciones principales:

* Conexion al servidor TCP.
* Registro de usuario mediante `CONNECT`.
* Consulta de usuarios mediante `LIST`.
* Chat privado mediante `MSG`.
* Envio y recepcion de archivos mediante `FILE`.
* Guardado automatico de archivos recibidos.
* Interfaz grafica con Tkinter.

---

# Requisitos

Sistema operativo Linux.

Python 3.

Tkinter.

Verificar Python:

```bash
python3 --version
```

Si falta Tkinter:

```bash
sudo apt install python3-tk
```

---

# Archivos relacionados

```text
cliente_pmchat.py
servidor.c
README_CLIENTE.md
README_SERVIDOR.md
```

El cliente necesita que el servidor este ejecutandose antes de conectarse.

---

# Ejecutar el servidor

En una terminal:

```bash
gcc servidor.c -o servidor
./servidor
```

Salida esperada:

```text
Servidor escuchando en puerto 5000
```

---

# Ejecutar el cliente

En otra terminal:

```bash
python3 cliente_pmchat.py
```

Valores por defecto:

```text
Usuario: Meli
Servidor: 127.0.0.1
Puerto: 5000
```

Presionar **Conectar**.

---

# Probar con dos clientes

Abrir dos terminales y ejecutar:

```bash
python3 cliente_pmchat.py
```

En el primer cliente usar:

```text
Meli
```

En el segundo cliente usar:

```text
Juan
```

Luego:

1. Presionar **Conectar** en ambos.
2. Presionar **Actualizar** si no aparece el otro usuario.
3. Hacer doble click sobre el contacto.
4. Escribir el mensaje en el campo inferior.
5. Presionar **Enviar** o la tecla **Enter**.

El campo de mensaje es de una sola linea.

---

# Enviar mensajes

Cuando se envia:

```text
Hola Juan
```

El cliente envia al servidor:

```text
MSG|Juan|Hola Juan
```

El destinatario recibe:

```text
MSG|Meli|Hola Juan
```

---

# Enviar archivos

Para enviar un archivo:

1. Abrir un chat con un usuario conectado.
2. Presionar **Adjuntar archivo**.
3. Elegir el archivo.
4. Esperar la confirmacion del servidor.
5. El destinatario recibe el archivo automaticamente.

El cliente envia primero:

```text
FILE|Juan|archivo.txt|1234
```

El servidor responde:

```text
READY
```

Luego el cliente envia los bytes reales del archivo.

---

# Archivos recibidos

Los archivos recibidos se guardan en:

```text
archivos_recibidos/
```

Si ya existe un archivo con el mismo nombre, se agrega un numero:

```text
documento.pdf
documento_1.pdf
documento_2.pdf
```

---

# Ventanas de la aplicacion

## Inicio de sesion

Permite ingresar:

* Nombre de usuario.
* Direccion del servidor.
* Puerto.

## Lista de contactos

Muestra usuarios conectados.

Botones:

* **Actualizar**: solicita `LIST`.
* **Desconectar**: envia `QUIT` y vuelve al inicio.
* **Abrir chat**: abre una ventana privada con el usuario seleccionado.

## Chat privado

Contiene:

* Historial con scroll.
* Boton para adjuntar archivo.
* Campo de mensaje siempre visible abajo.
* Boton **Enviar**.
* Estado de la conversacion.

---

# Protocolo usado

El cliente implementa los comandos:

```text
CONNECT
LIST
MSG
FILE
QUIT
```

Tambien interpreta respuestas:

```text
OK
USERS
MSG
FILE
READY
ERROR
BYE
```

---

# Validar sintaxis del cliente

```bash
python3 -m py_compile cliente_pmchat.py
```

Si no muestra errores, el archivo Python esta bien escrito.

---

# Problemas comunes

## No conecta

Verificar que el servidor este abierto:

```bash
./servidor
```

Verificar host y puerto:

```text
127.0.0.1
5000
```

## No aparece otro usuario

Presionar **Actualizar**.

Tambien revisar que ambos usuarios tengan nombres distintos.

## No se puede escribir en el chat

Cerrar y abrir de nuevo la ventana de chat.

El campo de mensaje esta abajo del historial. Si la ventana es muy chica, agrandarla verticalmente.

## No se abre la interfaz

Instalar Tkinter:

```bash
sudo apt install python3-tk
```

## Los archivos no aparecen

Revisar la carpeta:

```text
archivos_recibidos/
```

---

# Autor

Melisa Pacheco

Universidad Nacional de la Patagonia San Juan Bosco  
Facultad de Ingenieria - IF019 Redes y Transmision de Datos
