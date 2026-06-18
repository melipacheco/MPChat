# PMChat - Cliente y Servidor de Chat

Proyecto del Trabajo Practico 4 de Programacion de Sockets.

**Materia:** IF019 - Redes y Transmision de Datos  
**Alumno:** Melisa Pacheco  
**Año:** 2026

---

# Resumen

PMChat es una aplicacion de chat Cliente-Servidor usando sockets TCP.

Incluye:

* Servidor en C.
* Cliente grafico en Python.
* Protocolo de aplicacion propio.
* Mensajes privados.
* Lista de usuarios conectados.
* Transferencia de archivos.
* Pruebas automaticas del servidor.

---

# Archivos principales

```text
servidor.c              Servidor TCP en C
cliente_pmchat.py       Cliente grafico en Python/Tkinter
README_SERVIDOR.md      Documentacion del servidor
README_CLIENTE.md       Documentacion del cliente
tests/test_pmchat.py    Pruebas automaticas del protocolo
```

---

# Ejecucion rapida

## 1. Compilar servidor

```bash
gcc servidor.c -o servidor
```

## 2. Ejecutar servidor

```bash
./servidor
```

## 3. Ejecutar cliente

En otra terminal:

```bash
python3 cliente_pmchat.py
```

Para probar un chat real, abrir dos clientes y conectar dos usuarios distintos, por ejemplo `Meli` y `Juan`.

---

# Protocolo PMChat

El protocolo usa TCP y comandos de texto terminados en `\n`.

Formato:

```text
COMANDO|PARAMETRO1|PARAMETRO2|...
```

Comandos principales:

```text
CONNECT|usuario
LIST
MSG|destinatario|mensaje
FILE|destinatario|nombre_archivo|tamanio
QUIT
```

Respuestas principales:

```text
OK|Bienvenido
USERS|usuario1,usuario2
MSG|origen|mensaje
FILE|origen|nombre_archivo|tamanio
READY
BYE
ERROR|motivo
```

La documentacion completa del protocolo esta en:

```text
README_SERVIDOR.md
```

---

# Transferencia de archivos

La transferencia se realiza en dos partes:

1. Se envia un encabezado de texto:

```text
FILE|Juan|foto.jpg|20480
```

2. Luego de recibir:

```text
READY
```

el cliente envia exactamente `20480` bytes binarios.

Los archivos recibidos por el cliente grafico se guardan en:

```text
archivos_recibidos/
```

---

# Pruebas automaticas

Ejecutar:

```bash
python3 -m unittest tests/test_pmchat.py -v
```

Estas pruebas levantan el servidor, conectan clientes TCP reales y verifican:

* Registro de usuarios.
* Usuarios duplicados.
* Listado de usuarios.
* Mensajes privados.
* Errores.
* Transferencia de archivos.

---

# Documentacion especifica

Servidor:

```text
README_SERVIDOR.md
```

Cliente:

```text
README_CLIENTE.md
```

---

# Requisitos

Para el servidor:

```text
Linux
GCC
```

Para el cliente:

```text
Python 3
Tkinter
```

Instalar Tkinter si hace falta:

```bash
sudo apt install python3-tk
```

---

# Autor

Melisa Pacheco

Universidad Nacional de la Patagonia San Juan Bosco  
Facultad de Ingenieria - IF019 Redes y Transmision de Datos
