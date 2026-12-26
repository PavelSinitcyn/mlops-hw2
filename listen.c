// Bind before the Python interpreter starts. exec keeps the listener open.
#include <arpa/inet.h>
#include <stdio.h>
#include <unistd.h>

int main(void) {
    const int fd = socket(AF_INET, SOCK_STREAM, 0);
    const int reuse = 1;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(8080),
                               .sin_addr.s_addr = htonl(INADDR_ANY)};
    if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof reuse) ||
        bind(fd, (struct sockaddr *)&addr, sizeof addr) || listen(fd, 1024)) {
        perror("listen on 8080");
        return 1;
    }
    char number[16];
    snprintf(number, sizeof number, "%d", fd);
    execl("/usr/local/bin/python", "python", "serve.py", number, (char *)NULL);
    perror("start Python");
    return 1;
}
