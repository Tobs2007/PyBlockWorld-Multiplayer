#! /home/tobs/Documents/main/.venv/bin/python
import asyncio
import builtins
import cmd
import json
import os
import socket
import sys
from threading import Thread
import time
from typing import Any, override
from uuid import uuid4
import tabulate
from websockets import Server
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosedError
import logging




class World:
    def __init__(self,name="PyBlockWorld") -> None:
        
        self.worldId = str(uuid4())

        log.info(f"starting world {name} with id {self.worldId}")
        
        self.name = name
        self.discoverData = bytes("PyBlockWorld-Server-Discovery"+json.dumps({
            "name": self.name,
            "id": self.worldId
        }),"utf-8")

        
        

        self.worldBlocks: list[int|tuple[float, float, float]] =json.load(open(os.path.join(os.path.split(__file__)[0], 'world_template.json')))
        self.connections = set()


    async def broadcast(self, message, exclude = None):
        for connection in self.connections:
            if connection != exclude:
                try:
                    await connection.send(message)
                except ConnectionClosedError:
                    log.error("removing faulty client from websockets")
                    self.connections.remove(connection)
    async def send(self, ws: ServerConnection, command: str, data):
        
        message = {
            "command": command,
            "data": data
        }
        await ws.send(json.dumps(message))


    async def addBlock(self, block, origin):
        self.worldBlocks.append(block)
        await self.broadcast(json.dumps({"command": "add_block", "data": block}),origin)


    async def removeBlock(self, block, origin):
        x,y,z=block
        block=(x,y,z)
        for x in range(4):
            try:
                self.worldBlocks.remove([x+1,block])  # pyright: ignore[reportArgumentType]
            except:pass
            else:break
        await self.broadcast(json.dumps({"command": "rm_block", "data": block}),origin)
    
    async def handler(self,ws: ServerConnection):
        log.info("client connected")
        self.connections.add(ws)
        await self.send(ws, "add_block_multi",self.worldBlocks)
        await self.send(ws, "set_world_id",self.worldId)
        try:
            async for msg in ws:
                decodedMsg = json.loads(msg)
                command = decodedMsg["command"]
                
                data = decodedMsg["data"]

                match command:
                    case "add_block":
                        await self.addBlock(data, ws)
                    case "rm_block":
                        await self.removeBlock(data,ws)
                    case "logoff":
                        await self.broadcast(msg,ws)
                    case _: 
                        log.error("invalid command",command)
                        await ws.send(msg)
            
        except ConnectionClosedError:
            pass
            # await ws.send(msg)
        self.connections.remove(ws)
        log.info("client disconnected")

        
    




class connector:
    def __init__(self) -> None:
        self.worlds: list[World] = []
        self.running = True
        self.socksend = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        self.socksend.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        self.connections = []
        self.server: None | Server = None

        self.sockrec = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sockrec.bind(("",57895))
        self.sockrec.settimeout(3)

        self.socketThread = Thread(target=self.socketProxy)
        self.socketThread.start()

        self.discoverThread = Thread(target=self.broadcastSelf)
        self.discoverThread.start()

        

        self.wsThread = Thread(target=asyncio.run,args=(self.main(),))
        self.wsThread.start()
        # self.running = False

    def createWorld(self,name="PyBlockWorld"):
        self.worlds.append(World(name))

    def socketProxy(self):
        
        
        while True:
            try:
                data = self.sockrec.recv(1024)
            except TimeoutError: pass
            except OSError:
                log.info("udp proxie closed, breaking loop")
                break
            else:
                deconstructed: list[Any] = json.loads(str(data,"utf-8")[12:])
                
                reconstructed  = bytes("PyBlockWorld"+json.dumps(deconstructed),"utf-8")
                self.socksend.sendto(reconstructed,("239.17.191.126",57896))
        log.info("udp closed")
    def broadcastSelf(self):
        while self.running:
            for world in self.worlds:
                self.socksend.sendto(world.discoverData,("239.17.191.126",57896))
            time.sleep(5)

    async def handler(self,ws: ServerConnection):
        self.connections.append(ws)
        s =await ws.recv(True)
        for world in self.worlds:
            if world.worldId == s:
                await world.handler(ws)
                break
        
        await ws.close()

    async def main(self):
        async with serve(self.handler, "", 57895, write_limit=32000000) as server:
            self.server = server
            await server.serve_forever()

    def close(self):
        for connection in self.connections:
            asyncio.run(connection.close())
        self.sockrec.close()
        if self.server:
            # self.server.get_loop().stop()
            loop = self.server.get_loop()
            loop.stop()
            
            # while loop.is_running(): time.sleep(0.1)
            # asyncio.run(.wait_closed())
        self.running = False
        # self.wsThread.join()
        

class Settings:
    IS_SHELL: bool = False
    SHELL_PREFIX: str = ""
    FOCUSED_WORLD: World = None  # pyright: ignore[reportAssignmentType]




class shell(cmd.Cmd):
    prompt: str = ">"
    intro: str = "--PyBlockWorld-Server--"
    
    @override
    def precmd(_,a):  # pyright: ignore[reportIncompatibleMethodOverride]
        Settings.IS_SHELL = False
        return a
    
    @override
    def postcmd(_,a,b):  # pyright: ignore[reportIncompatibleMethodOverride]
        Settings.IS_SHELL = True
        print(Settings.FOCUSED_WORLD.name,end="",flush=True)
        return a

    def do_EOF(self,_):
        Settings.IS_SHELL= False
        return True
    def do_exit(self,*args):
        self.do_EOF(0)
    def do_start(self,name: str):
        if name:
            w.createWorld(name)
        else: w.createWorld()

    def do_worlds(self,_):
        wl = []
        for index, world in enumerate(w.worlds):
            wl.append([index,world.name,len(world.connections),world.worldId])
        print(tabulate.tabulate(wl,("","name","usercount","world id")))

    def do_focus(self,index):
        
        Settings.FOCUSED_WORLD = w.worlds[int(index)]
    def do_debug(self,line):
        print("\n".join([str(x.discoverData,"utf-8") for x in w.worlds]))

    def do_log(self,_):
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.INFO)
        
        log.addHandler(handler)
        input("press enter to return to shell")
        log.removeHandler(handler)
if __name__ == "__main__":
    log = logging.getLogger(__name__)
    logging.basicConfig(filename="Server.log",level=logging.INFO,format='%(asctime)s %(message)s')
    log.info("----starting server----")
    w = connector()
    w.createWorld()
    Settings.FOCUSED_WORLD = w.worlds[0]
    cli = shell()
    cli.cmdloop()
    log.info("exiting")
    w.close()
    log.info("----stopping server----")