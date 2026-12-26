"""Run Uvicorn on the listening socket inherited from the launcher."""
import socket
import sys
import uvicorn

sock = socket.socket(fileno=int(sys.argv[1]))
config = uvicorn.Config("app:app", access_log=False, ws="none", lifespan="off", backlog=1024)
uvicorn.Server(config).run(sockets=[sock])
