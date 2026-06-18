/*
 * Servidor PMChat
 *
 * Implementa un servidor de chat TCP con protocolo propio:
 *
 *   CONNECT|usuario
 *   LIST
 *   MSG|destinatario|mensaje
 *   FILE|destinatario|nombre_archivo|tamanio
 *   QUIT
 *
 * El servidor atiende multiples clientes con select(). No crea un hilo por
 * cliente: mantiene un conjunto de sockets activos y procesa el que tenga datos
 * disponibles.
 *
 * TCP entrega un flujo de bytes, no mensajes completos. Por eso cada cliente
 * tiene un buffer donde se acumulan datos hasta encontrar comandos terminados
 * en '\n'. Para FILE, luego del encabezado se reenvia exactamente la cantidad
 * de bytes indicada sin interpretarlos como texto.
 *
 * Compilar:
 *   gcc servidor.c -o servidor
 *
 * Ejecutar:
 *   ./servidor
 *
 * Autor: Pacheco Melisa
 * Fecha: 2026-06-15
 */
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/select.h>
#include <errno.h>
#include <stdarg.h>
#include <limits.h>
#include <signal.h>

#define PORT 5000
#define MAX_CLIENTES 20
#define BUFSIZE 8192
#define NAME_LEN 50

typedef enum {
    DESCONECTADO = 0,
    CONECTANDO,
    AUTENTICADO,
    CHATEANDO
} estado_t;

/* Informacion asociada a cada cliente conectado. */
typedef struct {
    int socket;
    char nombre[NAME_LEN];
    estado_t estado;
    char buf[BUFSIZE];
    int buf_len;
    struct sockaddr_in addr;
} Cliente;

Cliente clientes[MAX_CLIENTES];

int enviar_todo(int socket, const char *datos, size_t cantidad);

/* Deja la tabla de clientes en estado inicial. */
void inicializar_clientes()
{
    for(int i = 0; i < MAX_CLIENTES; i++)
    {
        clientes[i].socket = -1;
        clientes[i].nombre[0] = '\0';
        clientes[i].estado = DESCONECTADO;
        clientes[i].buf_len = 0;
    }
}

/* Busca un usuario conectado por nombre. Devuelve su indice o -1. */
int buscar_usuario_por_nombre(const char *nombre)
{
    for(int i = 0; i < MAX_CLIENTES; i++)
    {
        if(clientes[i].socket != -1 &&
           clientes[i].estado != DESCONECTADO &&
           strcmp(clientes[i].nombre, nombre) == 0)
        {
            return i;
        }
    }
    return -1;
}

/* Reserva una posicion libre para un nuevo socket aceptado. */
int agregar_cliente_socket(int socket, struct sockaddr_in *addr)
{
    for(int i = 0; i < MAX_CLIENTES; i++)
    {
        if(clientes[i].socket == -1)
        {
            clientes[i].socket = socket;
            clientes[i].nombre[0] = '\0';
            clientes[i].estado = CONECTANDO;
            clientes[i].buf_len = 0;
            if (addr) clientes[i].addr = *addr;
            return i;
        }
    }
    return -1;
}

/* Cierra el socket y limpia los datos asociados al cliente. */
void remover_cliente(int idx)
{
    if(idx < 0 || idx >= MAX_CLIENTES) return;
    if(clientes[idx].socket != -1) close(clientes[idx].socket);
    clientes[idx].socket = -1;
    clientes[idx].nombre[0] = '\0';
    clientes[idx].estado = DESCONECTADO;
    clientes[idx].buf_len = 0;
}

/* Envia una respuesta de texto terminada en '\n'. */
void enviar_linea(int socket, const char *fmt, ...)
{
    char tmp[BUFSIZE];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(tmp, sizeof(tmp), fmt, ap);
    va_end(ap);
    size_t l = strlen(tmp);
    if(l == 0 || tmp[l-1] != '\n') {
        if (l + 1 < sizeof(tmp)) tmp[l++] = '\n';
    }
    enviar_todo(socket, tmp, l);
}

/* Envia al cliente la lista de usuarios conectados con formato USERS|... */
void enviar_lista(int idx_cliente)
{
    char respuesta[BUFSIZE];
    respuesta[0] = '\0';
    strcat(respuesta, "USERS|");
    int first = 1;
    for(int i = 0; i < MAX_CLIENTES; i++)
    {
        if(clientes[i].socket != -1 && clientes[i].nombre[0] != '\0')
        {
            if(!first) strcat(respuesta, ",");
            strcat(respuesta, clientes[i].nombre);
            first = 0;
        }
    }
    enviar_linea(clientes[idx_cliente].socket, "%s", respuesta);
}

/*
 * Extrae una linea completa del buffer de un cliente.
 *
 * Devuelve 1 si encontro una linea terminada en '\n'. La linea queda reservada
 * con malloc y debe liberarse con free. Si no hay linea completa, devuelve 0.
 */
int asegurar_linea_en_buffer(Cliente *c, char **line_out)
{
    for(int i=0;i<c->buf_len;i++){
        if(c->buf[i] == '\n'){
            int linelen = i+1;
            char *line = (char*)malloc(linelen+1);
            memcpy(line, c->buf, linelen);
            line[linelen] = '\0';
            memmove(c->buf, c->buf + linelen, c->buf_len - linelen);
            c->buf_len -= linelen;
            *line_out = line;
            return 1;
        }
    }
    return 0;
}

/* Devuelve el cliente asociado a un nombre de usuario. */
Cliente* obtener_cliente_por_nombre(const char *nombre)
{
    int idx = buscar_usuario_por_nombre(nombre);
    if(idx == -1) return NULL;
    return &clientes[idx];
}

/*
 * send() puede enviar menos bytes que los solicitados. Esta funcion repite
 * send() hasta transmitir todo el bloque o detectar error.
 */
int enviar_todo(int socket, const char *datos, size_t cantidad)
{
    size_t enviados = 0;
    while(enviados < cantidad){
        ssize_t s = send(socket, datos + enviados, cantidad - enviados, MSG_NOSIGNAL);
        if(s <= 0) return -1;
        enviados += s;
    }
    return 0;
}

/*
 * Reenvia bytes binarios de un archivo desde un cliente origen hacia otro.
 *
 * Primero consume bytes que ya hayan quedado en origen->buf despues del
 * encabezado FILE. Luego sigue leyendo del socket hasta completar `size`.
 */
int reenviar_datos(Cliente *origen, int to_fd, size_t size)
{
    size_t remaining = size;
    char block[4096];

    if(origen->buf_len > 0){
        size_t disponibles = (size_t)origen->buf_len;
        size_t a_enviar = disponibles < remaining ? disponibles : remaining;

        if(enviar_todo(to_fd, origen->buf, a_enviar) < 0) return -1;

        memmove(origen->buf, origen->buf + a_enviar, origen->buf_len - (int)a_enviar);
        origen->buf_len -= (int)a_enviar;
        remaining -= a_enviar;
    }

    while(remaining > 0){
        ssize_t want = remaining > sizeof(block) ? sizeof(block) : remaining;
        ssize_t r = recv(origen->socket, block, want, 0);
        if(r <= 0) return -1;
        if(enviar_todo(to_fd, block, (size_t)r) < 0) return -1;
        remaining -= r;
    }
    return 0;
}

/* Indica si el cliente ya completo CONNECT correctamente. */
int cliente_autenticado(Cliente *c)
{
    return c->estado == AUTENTICADO || c->estado == CHATEANDO;
}

/* Convierte el tamanio recibido en FILE y valida que sea mayor que cero. */
int convertir_tamanio_archivo(const char *texto, size_t *tamanio)
{
    char *fin = NULL;
    long valor;

    errno = 0;
    valor = strtol(texto, &fin, 10);
    if(errno != 0 || fin == texto || *fin != '\0' || valor <= 0){
        return -1;
    }

    *tamanio = (size_t)valor;
    return 0;
}

/* Valida campos obligatorios del protocolo. */
int campo_vacio(const char *texto)
{
    return texto == NULL || texto[0] == '\0';
}

/* Interpreta una linea del protocolo y ejecuta el comando correspondiente. */
void manejar_comando(int idx, char *line)
{
    Cliente *c = &clientes[idx];
    // quitar salto de linea
    size_t L = strlen(line);
    if(L > 0 && line[L-1] == '\n') line[L-1] = '\0';

    char *rest = line;
    char *comando = strsep(&rest, "|");

    if(!comando){
        enviar_linea(c->socket, "ERROR|Comando invalido");
        return;
    }

    if(strcmp(comando, "CONNECT") != 0 &&
       strcmp(comando, "QUIT") != 0 &&
       !cliente_autenticado(c)){
        enviar_linea(c->socket, "ERROR|Comando invalido");
        return;
    }

    if(strcmp(comando, "CONNECT") == 0){
        char *usuario = rest;
        if(cliente_autenticado(c)){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        if(!usuario || strlen(usuario) == 0){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        if(buscar_usuario_por_nombre(usuario) != -1){
            enviar_linea(c->socket, "ERROR|Usuario existente");
            return;
        }
        strncpy(c->nombre, usuario, NAME_LEN-1);
        c->nombre[NAME_LEN-1] = '\0';
        c->estado = AUTENTICADO;
        enviar_linea(c->socket, "OK|Bienvenido");
        return;
    } else if(strcmp(comando, "LIST") == 0){
        if(c->estado == DESCONECTADO || c->estado == CONECTANDO){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        enviar_lista(idx);
        return;
    } else if(strcmp(comando, "MSG") == 0){
        char *dest = strsep(&rest, "|");
        char *msg = rest;
        if(!dest || !msg){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        Cliente *rcv = obtener_cliente_por_nombre(dest);
        if(!rcv){
            enviar_linea(c->socket, "ERROR|Usuario no encontrado");
            return;
        }
        enviar_linea(rcv->socket, "MSG|%s|%s", c->nombre, msg);
        return;
    } else if(strcmp(comando, "FILE") == 0){
        // rest = destinatario|archivo|tamanio
        char *dest = strsep(&rest, "|");
        char *filename = strsep(&rest, "|");
        char *size_s = rest;
        if(campo_vacio(dest) || campo_vacio(filename) || campo_vacio(size_s)){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        size_t size;
        if(convertir_tamanio_archivo(size_s, &size) < 0){
            enviar_linea(c->socket, "ERROR|Comando invalido");
            return;
        }
        Cliente *rcv = obtener_cliente_por_nombre(dest);
        if(!rcv){
            enviar_linea(c->socket, "ERROR|Usuario no encontrado");
            return;
        }
        // confirmar que el servidor esta listo para recibir el archivo
        if(enviar_todo(c->socket, "READY\n", 6) < 0){
            return;
        }
        // avisar al destinatario y reenviar los bytes sin interpretarlos como texto
        if(enviar_todo(rcv->socket, "FILE|", 5) < 0 ||
           enviar_todo(rcv->socket, c->nombre, strlen(c->nombre)) < 0 ||
           enviar_todo(rcv->socket, "|", 1) < 0 ||
           enviar_todo(rcv->socket, filename, strlen(filename)) < 0){
            enviar_linea(c->socket, "ERROR|Archivo no encontrado");
            return;
        }
        enviar_linea(rcv->socket, "|%zu", size);
        if(reenviar_datos(c, rcv->socket, size) < 0){
            enviar_linea(rcv->socket, "ERROR|Archivo no encontrado");
            enviar_linea(c->socket, "ERROR|Archivo no encontrado");
        }
        return;
    } else if(strcmp(comando, "QUIT") == 0){
        enviar_linea(c->socket, "BYE");
        remover_cliente(idx);
        return;
    } else {
        enviar_linea(c->socket, "ERROR|Comando invalido");
        return;
    }
}

int main()
{
    int servidor;
    struct sockaddr_in addr;

    inicializar_clientes();
    /* Evita que el proceso muera si se intenta enviar a un socket cerrado. */
    signal(SIGPIPE, SIG_IGN);

    servidor = socket(AF_INET, SOCK_STREAM, 0);// TCP 

    if(servidor < 0)
    {
        perror("socket");
        exit(EXIT_FAILURE);
    }

    int opt = 1;
    setsockopt(servidor, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = INADDR_ANY;
    addr.sin_port = htons(PORT);

    if(bind(servidor,
            (struct sockaddr*)&addr,
            sizeof(addr)) < 0)
    {
        perror("bind");
        exit(EXIT_FAILURE);
    }

    if(listen(servidor, 10) < 0){
        perror("listen");
        exit(EXIT_FAILURE);
    }

    printf("Servidor escuchando en puerto %d\n", PORT);

    /*
     * master mantiene todos los sockets activos.
     * readset es una copia temporal porque select() modifica el conjunto.
     */
    fd_set master, readset;
    FD_ZERO(&master);
    FD_SET(servidor, &master);
    int fdmax = servidor;

    while(1)
    {
        readset = master;
        if(select(fdmax+1, &readset, NULL, NULL, NULL) < 0){
            if(errno == EINTR) continue;
            perror("select");
            break;
        }

        /* Si el socket servidor esta listo, hay una nueva conexion pendiente. */
        if(FD_ISSET(servidor, &readset)){
            struct sockaddr_in cliaddr;
            socklen_t clilen = sizeof(cliaddr);
            int nuevo = accept(servidor, (struct sockaddr*)&cliaddr, &clilen);
            if(nuevo < 0){
                perror("accept");
            } else {
                int idx = agregar_cliente_socket(nuevo, &cliaddr);
                if(idx == -1){
                    enviar_linea(nuevo, "ERROR|Servidor lleno");
                    close(nuevo);
                } else {
                    FD_SET(nuevo, &master);
                    if(nuevo > fdmax) fdmax = nuevo;
                    printf("Nueva conexion fd=%d\n", nuevo);
                }
            }
        }

        /* Recorremos los clientes que tienen datos disponibles. */
        for(int fd = 0; fd <= fdmax; fd++){
            if(fd == servidor) continue;
            if(!FD_ISSET(fd, &readset)) continue;

            // encontrar cliente por fd
            int idx = -1;
            for(int i = 0; i < MAX_CLIENTES; i++){
                if(clientes[i].socket == fd){ idx = i; break;}
            }
            if(idx == -1){
                close(fd);
                FD_CLR(fd, &master);
                continue;
            }

            Cliente *c = &clientes[idx];
            char tmp[4096];
            ssize_t r = recv(fd, tmp, sizeof(tmp), 0);
            if(r <= 0){
                printf("Cliente fd=%d desconectado\n", fd);
                remover_cliente(idx);
                FD_CLR(fd, &master);
                continue;
            }
            if(c->buf_len + r >= BUFSIZE){
                // buffer overflow -> comando invalido y reset
                enviar_linea(c->socket, "ERROR|Comando invalido");
                c->buf_len = 0;
                continue;
            }
            memcpy(c->buf + c->buf_len, tmp, r);
            c->buf_len += r;

            // procesar todas las lineas completas
            char *line = NULL;
            while(asegurar_linea_en_buffer(c, &line)){
                // normalizamos CRLF
                line[strcspn(line, "\r\n")] = '\n';
                manejar_comando(idx, line);
                free(line);
                // si el cliente fue removido por QUIT, debes limpiar FD
                if(clientes[idx].socket == -1){
                    FD_CLR(fd, &master);
                    break;
                }
            }
        }
    }

    close(servidor);
    return 0;
}
