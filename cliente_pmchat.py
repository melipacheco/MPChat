#!/usr/bin/env python3
"""
Cliente grafico PMChat.

Este archivo contiene dos capas:

1. ClientePMChat: maneja sockets, protocolo PMChat y transferencia de archivos.
2. AplicacionPMChat/VentanaChat: construyen la interfaz grafica con Tkinter.

El cliente se comunica con el servidor C usando comandos de texto terminados en
salto de linea. Para archivos, primero recibe un encabezado FILE y luego lee
exactamente la cantidad de bytes indicada por el servidor.
"""

import os
import queue
import socket
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


TAM_BLOQUE = 4096
CARPETA_RECIBIDOS = "archivos_recibidos"


class ClientePMChat:
    """Cliente de red para el protocolo PMChat."""

    def __init__(self, eventos):
        """Inicializa el cliente.

        `eventos` es una cola usada para enviar novedades desde el hilo de red
        hacia la interfaz grafica, que corre en el hilo principal de Tkinter.
        """
        self.eventos = eventos
        self.socket = None
        self.nombre = ""
        self.conectado = False
        self.hilo_recepcion = None
        self.lock_envio = threading.Lock()
        self.evento_ready = threading.Event()
        self.ultimo_error = None

    def conectar(self, host, puerto, nombre):
        """Abre el socket TCP, registra el usuario y arranca el hilo receptor."""
        self.socket = socket.create_connection((host, int(puerto)), timeout=5)
        self.socket.settimeout(None)
        self.nombre = nombre
        self._enviar_linea(f"CONNECT|{nombre}")

        respuesta = self._recibir_linea_bloqueante()
        if respuesta != "OK|Bienvenido":
            self.socket.close()
            self.socket = None
            raise RuntimeError(respuesta or "No se recibio respuesta del servidor")

        self.conectado = True
        self.hilo_recepcion = threading.Thread(target=self._recibir_datos, daemon=True)
        self.hilo_recepcion.start()
        self.pedir_lista()

    def cerrar(self):
        """Cierra la conexion de forma controlada enviando QUIT si corresponde."""
        if not self.socket:
            return
        try:
            if self.conectado:
                self._enviar_linea("QUIT")
        except OSError:
            pass
        self.conectado = False
        try:
            self.socket.close()
        except OSError:
            pass
        self.socket = None

    def pedir_lista(self):
        """Solicita al servidor la lista de usuarios conectados."""
        self._enviar_linea("LIST")

    def enviar_mensaje(self, destino, mensaje):
        """Envia un mensaje privado al usuario indicado."""
        self._enviar_linea(f"MSG|{destino}|{mensaje}")

    def enviar_archivo(self, destino, ruta):
        """Envia un archivo en un hilo separado para no congelar la interfaz."""
        def tarea():
            nombre_archivo = os.path.basename(ruta)
            tamanio = os.path.getsize(ruta)

            self.evento_ready.clear()
            self.ultimo_error = None
            try:
                with self.lock_envio:
                    # El protocolo exige esperar READY antes de mandar bytes.
                    self._enviar_linea(f"FILE|{destino}|{nombre_archivo}|{tamanio}")
                    if not self.evento_ready.wait(timeout=10):
                        self.eventos.put(("error", "El servidor no confirmo READY para enviar el archivo."))
                        return
                    if self.ultimo_error:
                        self.eventos.put(("error", self.ultimo_error))
                        return

                    enviados = 0
                    with open(ruta, "rb") as archivo:
                        while True:
                            bloque = archivo.read(TAM_BLOQUE)
                            if not bloque:
                                break
                            self.socket.sendall(bloque)
                            enviados += len(bloque)
                            self.eventos.put(("archivo_progreso", destino, nombre_archivo, enviados, tamanio))

                self.eventos.put(("archivo_enviado", destino, nombre_archivo, tamanio))
            except OSError as exc:
                self.eventos.put(("error", f"No se pudo enviar el archivo: {exc}"))

        threading.Thread(target=tarea, daemon=True).start()

    def _enviar_linea(self, linea):
        """Envia una linea del protocolo terminada en \\n."""
        if not self.socket:
            raise RuntimeError("No hay conexion activa")
        self.socket.sendall((linea + "\n").encode("utf-8"))

    def _recibir_linea_bloqueante(self):
        """Lee una linea completa. Se usa solo durante CONNECT, antes del hilo."""
        datos = bytearray()
        while not datos.endswith(b"\n"):
            bloque = self.socket.recv(1)
            if not bloque:
                break
            datos.extend(bloque)
        return datos.decode("utf-8", errors="replace").strip()

    def _recibir_datos(self):
        """Recibe comandos y archivos desde el servidor.

        TCP entrega un flujo de bytes, no mensajes separados. Por eso se usa un
        buffer: primero se buscan lineas terminadas en \\n; si llega FILE, el
        cliente cambia temporalmente a modo binario hasta completar el archivo.
        """
        buffer = bytearray()
        archivo_pendiente = None

        try:
            while self.conectado:
                datos = self.socket.recv(TAM_BLOQUE)
                if not datos:
                    break
                buffer.extend(datos)

                while True:
                    if archivo_pendiente:
                        # En modo archivo, los bytes no se interpretan como texto.
                        origen, nombre_archivo, tamanio, recibidos = archivo_pendiente
                        faltantes = tamanio - len(recibidos)
                        if faltantes <= 0:
                            archivo_pendiente = None
                            continue
                        if not buffer:
                            break

                        tomar = min(faltantes, len(buffer))
                        recibidos.extend(buffer[:tomar])
                        del buffer[:tomar]

                        if len(recibidos) == tamanio:
                            ruta = self._guardar_archivo(nombre_archivo, recibidos)
                            self.eventos.put(("archivo_recibido", origen, nombre_archivo, tamanio, ruta))
                            archivo_pendiente = None
                        continue

                    pos = buffer.find(b"\n")
                    if pos == -1:
                        break

                    # En modo comando, una linea completa define la accion.
                    linea = bytes(buffer[:pos]).decode("utf-8", errors="replace").rstrip("\r")
                    del buffer[:pos + 1]

                    partes = linea.split("|", 3)
                    comando = partes[0] if partes else ""

                    if comando == "USERS":
                        usuarios = []
                        if len(partes) > 1 and partes[1]:
                            usuarios = [u for u in partes[1].split(",") if u and u != self.nombre]
                        self.eventos.put(("usuarios", usuarios))
                    elif comando == "MSG" and len(partes) >= 3:
                        origen = partes[1]
                        mensaje = partes[2] if len(partes) == 3 else partes[2] + "|" + partes[3]
                        self.eventos.put(("mensaje", origen, mensaje))
                    elif comando == "FILE" and len(partes) == 4:
                        origen = partes[1]
                        nombre_archivo = partes[2]
                        try:
                            tamanio = int(partes[3])
                        except ValueError:
                            self.eventos.put(("error", f"Tamano de archivo invalido: {linea}"))
                            continue
                        archivo_pendiente = (origen, nombre_archivo, tamanio, bytearray())
                    elif comando == "READY":
                        self.evento_ready.set()
                    elif comando == "ERROR":
                        self.ultimo_error = linea
                        self.evento_ready.set()
                        self.eventos.put(("error", linea))
                    elif comando == "BYE":
                        self.conectado = False
                        self.eventos.put(("desconectado",))
                        return
                    elif linea:
                        self.eventos.put(("info", linea))
        except OSError as exc:
            if self.conectado:
                self.eventos.put(("error", f"Conexion cerrada: {exc}"))
        finally:
            self.conectado = False
            self.eventos.put(("desconectado",))

    def _guardar_archivo(self, nombre_archivo, datos):
        """Guarda un archivo recibido evitando sobrescribir archivos existentes."""
        os.makedirs(CARPETA_RECIBIDOS, exist_ok=True)
        nombre_seguro = os.path.basename(nombre_archivo) or "archivo"
        base, ext = os.path.splitext(nombre_seguro)
        ruta = os.path.join(CARPETA_RECIBIDOS, nombre_seguro)
        contador = 1

        while os.path.exists(ruta):
            ruta = os.path.join(CARPETA_RECIBIDOS, f"{base}_{contador}{ext}")
            contador += 1

        with open(ruta, "wb") as archivo:
            archivo.write(datos)
        return ruta


class AplicacionPMChat:
    """Ventana principal: login, lista de contactos y coordinacion de eventos."""

    def __init__(self):
        self.raiz = tk.Tk()
        self.raiz.title("PMChat")
        self.raiz.geometry("460x700")
        self.raiz.minsize(420, 620)
        self.raiz.configure(bg="#eaf2ff")

        self.eventos = queue.Queue()
        self.cliente = ClientePMChat(self.eventos)
        self.ventanas_chat = {}
        self.usuarios = []

        self.nombre_var = tk.StringVar(value="Meli")
        self.host_var = tk.StringVar(value="127.0.0.1")
        self.puerto_var = tk.StringVar(value="5000")
        self.estado_var = tk.StringVar(value="Estado: Desconectado")

        self._configurar_estilos()
        self._crear_login()
        self.raiz.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.raiz.after(100, self._procesar_eventos)

    def ejecutar(self):
        """Inicia el bucle principal de Tkinter."""
        self.raiz.mainloop()

    def _configurar_estilos(self):
        """Define estilos visuales usados por la interfaz."""
        estilo = ttk.Style()
        estilo.theme_use("clam")
        estilo.configure("Titulo.TLabel", font=("Arial", 32, "bold"), background="#eaf2ff")
        estilo.configure("Subtitulo.TLabel", font=("Arial", 16), background="#eaf2ff")
        estilo.configure("Etiqueta.TLabel", font=("Arial", 12), background="#eaf2ff")
        estilo.configure("Boton.TButton", font=("Arial", 12, "bold"), padding=10)

    def _limpiar(self):
        """Elimina los widgets de la ventana principal antes de cambiar de vista."""
        for widget in self.raiz.winfo_children():
            widget.destroy()

    def _crear_login(self):
        """Construye la pantalla inicial de conexion."""
        self._limpiar()
        self.raiz.title("PMChat")

        barra = tk.Frame(self.raiz, bg="#0046b8", height=42)
        barra.pack(fill="x")
        tk.Label(barra, text="👥 PMChat", fg="white", bg="#0046b8", font=("Arial", 16, "bold")).pack(side="left", padx=12)

        cuerpo = tk.Frame(self.raiz, bg="#eaf2ff")
        cuerpo.pack(fill="both", expand=True, padx=34, pady=28)

        tk.Label(cuerpo, text="👥", bg="#eaf2ff", font=("Arial", 58)).pack(pady=(10, 0))
        ttk.Label(cuerpo, text="PMChat", style="Titulo.TLabel").pack()
        ttk.Label(cuerpo, text="Conectate para chatear", style="Subtitulo.TLabel").pack(pady=(0, 34))

        ttk.Separator(cuerpo).pack(fill="x", pady=(0, 10))
        ttk.Label(cuerpo, text="Iniciar sesion", style="Etiqueta.TLabel", font=("Arial", 13, "bold")).pack(anchor="w", pady=(0, 18))

        ttk.Label(cuerpo, text="Ingresa tu nombre de usuario:", style="Etiqueta.TLabel").pack(anchor="w")
        ttk.Entry(cuerpo, textvariable=self.nombre_var, font=("Arial", 14)).pack(fill="x", pady=(8, 24), ipady=8)

        fila_servidor = tk.Frame(cuerpo, bg="#eaf2ff")
        fila_servidor.pack(fill="x", pady=(0, 30))

        caja_host = tk.Frame(fila_servidor, bg="#eaf2ff")
        caja_host.pack(side="left", fill="x", expand=True, padx=(0, 18))
        ttk.Label(caja_host, text="Servidor:", style="Etiqueta.TLabel").pack(anchor="w")
        ttk.Entry(caja_host, textvariable=self.host_var, font=("Arial", 13)).pack(fill="x", pady=(8, 0), ipady=7)

        caja_puerto = tk.Frame(fila_servidor, bg="#eaf2ff")
        caja_puerto.pack(side="left")
        ttk.Label(caja_puerto, text="Puerto:", style="Etiqueta.TLabel").pack(anchor="w")
        ttk.Entry(caja_puerto, textvariable=self.puerto_var, font=("Arial", 13), width=8).pack(pady=(8, 0), ipady=7)

        ttk.Button(cuerpo, text="🏃  Conectar", style="Boton.TButton", command=self._conectar).pack(pady=18, ipadx=24)

        pie = tk.Frame(self.raiz, bg="#eaf2ff", bd=1, relief="sunken")
        pie.pack(fill="x", side="bottom")
        tk.Label(pie, text="●", fg="#20b12f", bg="#eaf2ff", font=("Arial", 16)).pack(side="left", padx=(14, 6), pady=10)
        tk.Label(pie, textvariable=self.estado_var, bg="#eaf2ff", font=("Arial", 11)).pack(side="left")

    def _crear_contactos(self):
        """Construye la pantalla de usuarios conectados."""
        self._limpiar()
        self.raiz.title("PMChat")

        barra = tk.Frame(self.raiz, bg="#0046b8", height=42)
        barra.pack(fill="x")
        tk.Label(barra, text="👥 PMChat", fg="white", bg="#0046b8", font=("Arial", 16, "bold")).pack(side="left", padx=12)

        menu = tk.Frame(self.raiz, bg="#f7f7f7", bd=1, relief="groove")
        menu.pack(fill="x")
        ttk.Button(menu, text="Actualizar", command=self.cliente.pedir_lista).pack(side="left", padx=8, pady=5)
        ttk.Button(menu, text="Desconectar", command=self._desconectar).pack(side="left", padx=4, pady=5)

        encabezado = tk.Frame(self.raiz, bg="#f7f7f7", padx=22, pady=14)
        encabezado.pack(fill="x")
        tk.Label(encabezado, text="👤", bg="#f7f7f7", font=("Arial", 42)).pack(side="left")
        textos = tk.Frame(encabezado, bg="#f7f7f7")
        textos.pack(side="left", padx=12)
        tk.Label(textos, text=self.cliente.nombre, bg="#f7f7f7", font=("Arial", 18, "bold")).pack(anchor="w")
        tk.Label(textos, text="● En linea", fg="green", bg="#f7f7f7", font=("Arial", 12)).pack(anchor="w")

        tk.Label(self.raiz, text="Contactos en linea", bg="#dce9ff", anchor="w", font=("Arial", 14), padx=20, pady=12).pack(fill="x")

        self.lista_contactos = tk.Listbox(self.raiz, font=("Arial", 15), activestyle="none", bd=0, highlightthickness=0)
        self.lista_contactos.pack(fill="both", expand=True, padx=18, pady=10)
        self.lista_contactos.bind("<Double-Button-1>", self._abrir_chat_seleccionado)

        acciones = tk.Frame(self.raiz, bg="#f7f7f7")
        acciones.pack(fill="x", padx=18, pady=(0, 10))
        ttk.Button(acciones, text="💬 Abrir chat", command=self._abrir_chat_seleccionado).pack(side="left")
        ttk.Button(acciones, text="↻ Actualizar", command=self.cliente.pedir_lista).pack(side="right")

        pie = tk.Frame(self.raiz, bg="#f7f7f7", bd=1, relief="sunken")
        pie.pack(fill="x", side="bottom")
        tk.Label(pie, text="●", fg="#20b12f", bg="#f7f7f7", font=("Arial", 16)).pack(side="left", padx=(14, 6), pady=10)
        tk.Label(pie, textvariable=self.estado_var, bg="#f7f7f7", font=("Arial", 11)).pack(side="left")

        self._actualizar_lista_contactos()

    def _conectar(self):
        """Lee los datos del formulario e intenta conectarse al servidor."""
        nombre = self.nombre_var.get().strip()
        host = self.host_var.get().strip()
        puerto = self.puerto_var.get().strip()

        if not nombre or "|" in nombre:
            messagebox.showerror("PMChat", "Ingresa un nombre valido, sin el caracter |.")
            return

        try:
            self.cliente.conectar(host, puerto, nombre)
        except Exception as exc:
            self.estado_var.set("Estado: Desconectado")
            messagebox.showerror("PMChat", f"No se pudo conectar: {exc}")
            return

        self.estado_var.set(f"Conectado a {host}:{puerto}")
        self._crear_contactos()

    def _desconectar(self):
        """Desconecta el cliente y vuelve a la pantalla inicial."""
        self.cliente.cerrar()
        self.estado_var.set("Estado: Desconectado")
        self.usuarios = []
        for ventana in list(self.ventanas_chat.values()):
            ventana.destroy()
        self.ventanas_chat.clear()
        self._crear_login()

    def _actualizar_lista_contactos(self):
        """Refresca el Listbox de contactos con los usuarios actuales."""
        if not hasattr(self, "lista_contactos"):
            return
        self.lista_contactos.delete(0, tk.END)
        for usuario in self.usuarios:
            self.lista_contactos.insert(tk.END, f"👤  {usuario}    En linea")

    def _abrir_chat_seleccionado(self, _evento=None):
        """Abre el chat del contacto seleccionado en la lista."""
        seleccion = self.lista_contactos.curselection()
        if not seleccion:
            return
        usuario = self.usuarios[seleccion[0]]
        self._abrir_chat(usuario)

    def _abrir_chat(self, usuario):
        """Crea o enfoca la ventana de chat de un usuario."""
        if usuario in self.ventanas_chat and self.ventanas_chat[usuario].winfo_exists():
            self.ventanas_chat[usuario].lift()
            return
        self.ventanas_chat[usuario] = VentanaChat(self, usuario)

    def _procesar_eventos(self):
        """Procesa eventos generados por el hilo de red sin bloquear Tkinter."""
        try:
            while True:
                evento = self.eventos.get_nowait()
                tipo = evento[0]

                if tipo == "usuarios":
                    self.usuarios = sorted(evento[1])
                    self._actualizar_lista_contactos()
                elif tipo == "mensaje":
                    _, origen, mensaje = evento
                    self._abrir_chat(origen)
                    self.ventanas_chat[origen].agregar_mensaje(origen, mensaje)
                elif tipo == "archivo_recibido":
                    _, origen, nombre, tamanio, ruta = evento
                    self._abrir_chat(origen)
                    self.ventanas_chat[origen].agregar_archivo_recibido(origen, nombre, tamanio, ruta)
                elif tipo == "archivo_enviado":
                    _, destino, nombre, tamanio = evento
                    if destino in self.ventanas_chat:
                        self.ventanas_chat[destino].agregar_info(f"Archivo enviado: {nombre} ({tamanio} bytes)")
                elif tipo == "archivo_progreso":
                    _, destino, nombre, enviados, tamanio = evento
                    if destino in self.ventanas_chat:
                        self.ventanas_chat[destino].actualizar_estado(f"Enviando {nombre}: {enviados}/{tamanio} bytes")
                elif tipo == "error":
                    messagebox.showerror("PMChat", evento[1])
                elif tipo == "info":
                    self.estado_var.set(evento[1])
                elif tipo == "desconectado":
                    self.estado_var.set("Estado: Desconectado")
        except queue.Empty:
            pass
        self.raiz.after(100, self._procesar_eventos)

    def _cerrar(self):
        """Cierra la aplicacion y la conexion activa."""
        self.cliente.cerrar()
        self.raiz.destroy()


class VentanaChat(tk.Toplevel):
    """Ventana privada para conversar con un usuario."""

    def __init__(self, app, usuario):
        super().__init__(app.raiz)
        self.app = app
        self.usuario = usuario
        self.mensaje_var = tk.StringVar()
        self.title(f"Chat - {usuario}")
        self.geometry("520x650")
        self.minsize(460, 520)

        barra = tk.Frame(self, bg="#0046b8", height=40)
        barra.pack(fill="x")
        tk.Label(barra, text=f"💬 Chat - {usuario}", fg="white", bg="#0046b8", font=("Arial", 15, "bold")).pack(side="left", padx=12)

        menu = tk.Frame(self, bg="#f7f7f7", bd=1, relief="groove")
        menu.pack(fill="x")
        ttk.Button(menu, text="Adjuntar archivo", command=self._adjuntar_archivo).pack(side="left", padx=8, pady=5)

        encabezado = tk.Frame(self, bg="#f7f7f7", padx=18, pady=10)
        encabezado.pack(fill="x")
        tk.Label(encabezado, text="👤", bg="#f7f7f7", font=("Arial", 36)).pack(side="left")
        textos = tk.Frame(encabezado, bg="#f7f7f7")
        textos.pack(side="left", padx=10)
        tk.Label(textos, text=usuario, bg="#f7f7f7", font=("Arial", 17, "bold")).pack(anchor="w")
        tk.Label(textos, text="● En linea", fg="green", bg="#f7f7f7", font=("Arial", 12)).pack(anchor="w")

        self.estado = tk.StringVar(value="Listo")
        tk.Label(self, textvariable=self.estado, bg="#f7f7f7", anchor="w", padx=12, pady=7).pack(fill="x", side="bottom")

        entrada_frame = tk.Frame(self, bg="#f7f7f7")
        entrada_frame.pack(fill="x", side="bottom", padx=12, pady=(0, 8))
        tk.Label(entrada_frame, text="Mensaje:", bg="#f7f7f7", font=("Arial", 11, "bold")).pack(anchor="w")

        fila_entrada = tk.Frame(entrada_frame, bg="#f7f7f7")
        fila_entrada.pack(fill="x", pady=(4, 0))

        self.entrada = tk.Entry(
            fila_entrada,
            font=("Arial", 12),
            textvariable=self.mensaje_var,
            bg="white",
            fg="black",
            insertbackground="black",
            relief="solid",
            bd=1,
            state="normal",
            takefocus=True,
        )
        self.entrada.pack(side="left", fill="x", expand=True, ipady=12)
        self.entrada.bind("<Return>", self._enviar_mensaje)
        self.entrada.bind("<Control-Return>", self._enviar_mensaje)
        self.entrada.bind("<Button-1>", self._enfocar_entrada_evento)
        entrada_frame.bind("<Button-1>", self._enfocar_entrada_evento)
        fila_entrada.bind("<Button-1>", self._enfocar_entrada_evento)
        ttk.Button(fila_entrada, text="Enviar", command=self._enviar_mensaje).pack(side="left", padx=(10, 0), fill="y")

        herramientas = tk.Frame(self, bg="#f7f7f7")
        herramientas.pack(fill="x", side="bottom", padx=12)
        ttk.Button(herramientas, text="📎 Adjuntar archivo", command=self._adjuntar_archivo).pack(side="left", pady=5)

        marco_historial = tk.Frame(self)
        marco_historial.pack(fill="both", expand=True, padx=12, pady=(0, 8))

        self.historial = tk.Text(marco_historial, wrap="word", state="disabled", font=("Arial", 12), padx=10, pady=10)
        scroll = ttk.Scrollbar(marco_historial, command=self.historial.yview)
        self.historial.configure(yscrollcommand=scroll.set)
        self.historial.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.historial.tag_configure("yo", foreground="#b00000", font=("Arial", 12, "bold"))
        self.historial.tag_configure("otro", foreground="#0046c7", font=("Arial", 12, "bold"))
        self.historial.tag_configure("info", foreground="#666666")

        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.bind("<KeyPress>", self._redirigir_teclado)
        self.after(100, self._enfocar_entrada)
        self.after(350, self._enfocar_entrada)
        self.after(800, self._enfocar_entrada)

    def agregar_mensaje(self, autor, mensaje):
        """Agrega un mensaje al historial del chat."""
        hora = time.strftime("%H:%M")
        etiqueta = "yo" if autor == self.app.cliente.nombre else "otro"
        self._insertar(f"[{hora}] {autor}:\n", etiqueta)
        self._insertar(f"{mensaje}\n\n")
        self.estado.set(f"Ultimo mensaje recibido a las {hora}")

    def agregar_info(self, texto):
        """Agrega una linea informativa al historial."""
        self._insertar(f"{texto}\n\n", "info")
        self.estado.set(texto)

    def agregar_archivo_recibido(self, autor, nombre, tamanio, ruta):
        """Muestra en el chat que se recibio un archivo."""
        hora = time.strftime("%H:%M")
        self._insertar(f"[{hora}] {autor} envio un archivo:\n", "otro")
        self._insertar(f"📄 {nombre} ({tamanio} bytes)\nGuardado en: {ruta}\n\n")
        self.estado.set(f"Archivo recibido a las {hora}")

    def actualizar_estado(self, texto):
        """Actualiza la barra de estado inferior del chat."""
        self.estado.set(texto)

    def _insertar(self, texto, tag=None):
        """Inserta texto en el historial, que normalmente esta en solo lectura."""
        self.historial.configure(state="normal")
        self.historial.insert(tk.END, texto, tag)
        self.historial.configure(state="disabled")
        self.historial.see(tk.END)

    def _enviar_mensaje(self, _evento=None):
        """Envia el contenido del input al usuario de esta ventana."""
        mensaje = self.mensaje_var.get().strip()
        if not mensaje:
            return "break"
        try:
            self.app.cliente.enviar_mensaje(self.usuario, mensaje)
            self.agregar_mensaje(self.app.cliente.nombre, mensaje)
            self.mensaje_var.set("")
        except Exception as exc:
            messagebox.showerror("PMChat", f"No se pudo enviar el mensaje: {exc}")
        return "break"

    def _enfocar_entrada(self):
        """Fuerza el foco al campo de mensaje."""
        self.lift()
        self.deiconify()
        self.entrada.focus_force()
        self.entrada.icursor(tk.END)

    def _enfocar_entrada_evento(self, _evento=None):
        """Adaptador para eventos de mouse que enfocan el input."""
        self._enfocar_entrada()
        return None

    def _redirigir_teclado(self, evento):
        """Redirige teclas al input si otro widget de la ventana quedo enfocado."""
        if evento.widget == self.entrada:
            return None

        if evento.keysym == "Return":
            return self._enviar_mensaje()

        if evento.keysym == "BackSpace":
            self._enfocar_entrada()
            texto = self.mensaje_var.get()
            self.mensaje_var.set(texto[:-1])
            self.entrada.icursor(tk.END)
            return "break"

        if evento.keysym == "Delete":
            return "break"

        if evento.char and evento.char.isprintable() and not (evento.state & 0x4):
            self._enfocar_entrada()
            self.entrada.insert(tk.INSERT, evento.char)
            return "break"

        return None

    def _adjuntar_archivo(self):
        """Abre el selector de archivos y envia el archivo elegido."""
        ruta = filedialog.askopenfilename(title="Seleccionar archivo")
        if not ruta:
            return
        self.agregar_info(f"Enviando archivo: {os.path.basename(ruta)}")
        self.app.cliente.enviar_archivo(self.usuario, ruta)

    def _cerrar(self):
        """Cierra esta ventana de chat y la quita del registro principal."""
        self.app.ventanas_chat.pop(self.usuario, None)
        self.destroy()


if __name__ == "__main__":
    AplicacionPMChat().ejecutar()
