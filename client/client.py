import asyncio
from collections import deque
import json
from json.decoder import JSONDecodeError
import math
import os
import socket
import struct
import threading
import time
from typing import Any, override
from uuid import uuid4
import numpy as np
from pyblockworld import (
    AIR,
    BRICK,
    GRASS,
    Model,
    SAND,
    STONE,
    Window,
    World,
    key,
)
import pyglet
from pyglet.gl import (
    GL_PROJECTION,
    GL_QUADS,
    glLoadIdentity,
    glMatrixMode,
    gluPerspective,
)
from pyglet.graphics import TextureGroup
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosedError



class networkableModel(Model):
    materialMapping: dict[int, list[int] | int] = {
            0: AIR,
            1: GRASS,
            2: SAND,
            3: BRICK,
            4: STONE,
            }
    def __init__(self, bw):  # pyright: ignore[reportMissingParameterType]
        self._bw: networkableWorld
        self._bw = bw
        self.fullState: list[Any] = []
        super().__init__()


    @override
    def _initialize(self):
        pass


    @override
    def add_block(self, position: tuple[float, float, float], texture: list[int] | int, immediate: bool = True, isFromNetwork: bool = False):
        if position in self.world:
            self.remove_block(position, immediate,True)
        super().add_block(position, texture, immediate=immediate)
        block = [
            self.getMatFromObj(texture),
            position
        ]

        self.fullState.append(block)
        if not isFromNetwork:
            self._bw.connection.sendToServer("add_block",block)


    @override
    def remove_block(self, position: tuple[float, float, float], immediate=True, isFromNetwork=False):  # pyright: ignore[reportMissingParameterType]
        if position in self.world:
            
            super().remove_block(position, immediate)
            block = [0,position]

            for x in range(4):
                try:
                    self.fullState.remove([x+1,block])
                except:pass
                else:break
            if not isFromNetwork:

                self._bw.connection.sendToServer("rm_block",position)


    
    def getMatFromObj(self, obj: list[int] | int) -> int:
        for mat in self.materialMapping.items():
            if mat[1] == obj:
                return mat[0]
        return 0



class networkableWindow(Window):
    def __init__(self,bw, *args, **kwargs):  # pyright: ignore[reportMissingParameterType]
        super().__init__(*args, **kwargs)
        self.model = networkableModel(bw)
        self.playerBatch = pyglet.graphics.Batch()
        self._bw = bw

    @override
    def set_3d(self):
        super().set_3d()
        width, height = self.get_size()
        glMatrixMode(GL_PROJECTION)
        glLoadIdentity()
        gluPerspective(90.0, width / float(height), 0.1, 60.0)



        

class networkableWorld(World):
    
    def __init__(self, ip: str, port: int, port_socket: int,worldId: str, name: str="PyBlockWorld"):  # pyright: ignore[reportMissingSuperCall]
        

        self.window: networkableWindow = networkableWindow(width=800, height=600, 
            caption=name, resizable=True, bw = self)

        self.model = self.window.model
        
        self.server_ip = ip
        self.castGrp = "239.17.191.126"
        self.server_port = port
        self.server_port_socket = port_socket
        self.worldId = worldId
        self.connection = connector(f"ws://{ip}:{port}", self)
        
        self.isStarted = False

        self.window.unknown_key_pressed = self.unknown_key_pressed
        self.player = playerManager(self)


    @override
    def unknown_key_pressed(self, symbol: int):
        match symbol:
            case key.B:
                for x in range(100):
                    self.connection.sendToServer("test",[x])
            case _: pass

    
    @override
    def run(self):
        try:
            self.isStarted = True
            super().run()
        except Exception as e:
            raise e
        finally:
            self.connection.sendToServer("logoff",self.player.playerId)
            self.connection.connected = True
            self.connection.stop()



class connector:
    def __init__(self, address: str, bw: networkableWorld) -> None:
        self.queue = deque()
        self.address = address
        self.__running = True
        self._bw = bw
        
        self.connected = False
        
        self._connectionThread = threading.Thread(
            target=asyncio.run,
            args=(self.connectionHandler(),)
            )

        self._connectionThread.start()

        while not self.connected: pass


    async def connectionHandler(self):
        print("starting connection")
        async with connect(self.address, max_size=3200000) as ws:
            await ws.send(self._bw.worldId)
            initialBlocksData = json.loads(await ws.recv())
            for block in initialBlocksData["data"]:
                self.setBlock(block,immediate=False)
            self.connected = True

            await asyncio.gather(
                self.receiver(ws),
                self.sender(ws),
                )

    async def receiver(self, ws: ClientConnection):
        try:
            async for msg in ws:
                decoded = json.loads(msg)
                
                command = decoded["command"]

                data = decoded["data"]
                match command:
                    case "add_block":
                        self.setBlock(data)
                    
                    case "add_block_multi":
                        for block in data:
                            self.setBlock(block,immediate=False)
                    
                    case "logoff":
                        self._bw.player.removePlayer(data)

                    case "rm_block":
                        x,y,z=data
                        data=(x,y,z)
                        self._bw.model.remove_block(data, isFromNetwork=True)

                    case "ch_cast_group":
                        self._bw.castGrp = data

                    case "set_world_id":
                        self._bw.worldId = data

                    case _:
                        print("invalid command received: ",command)
        except ConnectionClosedError:
            print("connection closed, shutting down")
            self.stop()


    async def sender(self, ws: ClientConnection):
        print("starting sender")
        while True:
            while len(self.queue) == 0 and self.__running: await asyncio.sleep(0.1)
            
            localQueue = self.queue.copy()
            self.queue.clear()
            for msg in localQueue:
                await ws.send(msg)
            if not self.__running: break
        await ws.close()
        self.connected = False
        print("sender closed")



    def setBlock(self, data, immediate = True):  # pyright: ignore[reportMissingParameterType]
        pos = data[1][0],data[1][1],data[1][2]

        texture = self._bw.model.materialMapping[data[0]]

        self._bw.model.add_block(
            pos,
            texture,
            immediate=immediate,
            isFromNetwork= True
            )



    def stop(self):
        print("request close connection")
        self._bw.player.close()
        self.connected = False
        self.__running = False
        self._connectionThread.join()



    

    def sendToServer(self,command: str, args):  # pyright: ignore[reportMissingParameterType]
        
        message = json.dumps({
                        "command": command,
                        "data": args
                    })
        self.queue.append(message)
        return len(self.queue)



class playerManager:
    def __init__(self, bw: networkableWorld) -> None:
        self._bw = bw
        
        self._playerData = {}

        self.playerId = str(uuid4())
        
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR,1)
        self.sock.bind(("",self._bw.server_port_socket))
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, struct.pack("4sl", socket.inet_aton(self._bw.castGrp), socket.INADDR_ANY))
        self.sock.setblocking(False)
        
        self.socketThread = threading.Thread(target=self.socketManager)
        self.socketThread.start()
        
        self.textureGroup = TextureGroup(pyglet.image.load(os.path.join(os.path.split(__file__)[0], 'Textures.png')).get_texture())

        self._bw.model.group = self.textureGroup
        
        self.defaultPlayer = self.loadPlayerModel()
        pyglet.clock.schedule_interval(
            lambda _: 
                self.sock.sendto(bytes(
                    "PyBlockWorld"+json.dumps(
                        [
                                self._bw.worldId,
                                self.playerId,
                                self._bw.player_position(),
                                self._bw.window.rotation
                            ]
                        ),
                            "utf-8"
                    ),
                        (self._bw.server_ip,self._bw.server_port)
                ),
            0.01)


        

    def loadPlayerModel(self):
        model = []
        for x in range(6):
            model.extend(self.getModelSideBounds(x))
        return model


    def getModelSideBounds(self,side: int):

        x,y=side, 16
        sx, sy = 1/32,1/32
        dx = x * sx
        dy = y * sy
        return dx, dy, dx + sx, dy, dx + sx, dy + sy, dx, dy + sy

    def getPlayerModel(self, position: tuple[float, float, float], rotation: list[float], texture: Any, playerId: str):
        
        x, y, z = position
        vertex_data = self.cube_vertices(x, y, z, 0.25,rotation[0],rotation[1])
        texture_data = list(texture)

        if playerId in self._playerData.keys():
            self._playerData.pop(playerId).delete()
        
        self._playerData[playerId] = self._bw.model.batch.add(24,GL_QUADS,self._bw.model.group,
            ('v3f/static', vertex_data),
            ('t2f/static', texture_data))
        
    
    def cube_vertices(self, x: float, y: float, z: float, n: float, rotx: float, roty: float):
        """ Return the vertices of the cube at position x, y, z with size 2*n.

        """
        points = [
            [-n,-n,-n],[ n,-n,-n],
            [-n,-n, n],[ n,-n, n],

            [-n, n,-n],[ n, n,-n],
            [-n, n, n],[ n, n, n],
            ]

        radx = np.radians(-rotx)
        rady = np.radians(roty)

        csx = math.cos(radx)
        snx = math.sin(radx)
        csy = math.cos(rady)
        sny = math.sin(rady)

        mh = np.array([
            [csx, 0, snx],
            [0, 1, 0],
            [-snx, 0, csx]
        ])

        mv = np.array([
            [1, 0, 0],
            [0, csy, -sny],
            [0, sny, csy]
        ])

        rot1 = np.dot(mh,mv)
        rota = []
        for point in points:
            rota.append(np.dot(rot1,point))

        

        verteces = [
            rota[4],rota[6],rota[7],rota[5],
            rota[0],rota[1],rota[3],rota[2],
            rota[0],rota[2],rota[6],rota[4],
            rota[3],rota[1],rota[5],rota[7],
            rota[2],rota[3],rota[7],rota[6],
            rota[1],rota[0],rota[4],rota[5],
        ]

        appended = []
        for point in verteces:
            tx, ty, tz = point
            appended.append(tx+x)
            appended.append(ty+y)
            appended.append(tz+z)
        return appended

    def socketManager(self):
        while not self._bw.isStarted: pass
        time.sleep(1)
        while self._bw.connection.connected:
            try:
                data = self.sock.recv(1024)
            except BlockingIOError: pass
            except OSError: break
            else:
                if data[:12] == bytes("PyBlockWorld","utf-8"):
                    if data[:29] == bytes("PyBlockWorld-Server-Discovery","utf-8"):
                        pass
                    else:
                        try:
                            data: [str|list[float]] = json.loads(str(data,"utf-8")[12:])  # pyright: ignore[reportInvalidTypeForm, reportGeneralTypeIssues]
                        except JSONDecodeError:
                            print("failed to parse",data)
                        if data[1] != self.playerId and data[0] == self._bw.worldId:
                            
                            self.getPlayerModel(tuple(data[2]), data[3], self.defaultPlayer, data[1])


    def close(self):
        self.sock.close()

    def removePlayer(self, id: str):
        if id in self._playerData.keys():
            self._playerData.pop(id).delete()



class serverDiscovery:
    def __init__(self, portRec: int = 57895, portSend: int = 57896):
        self.portReceive = portRec
        self.portSend = portSend

        self.discovered = []

        

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR,1)
        self.sock.bind(("",portSend))
        interfaceIp = socket.gethostbyname(socket.gethostname())
        print("using", interfaceIp,"for searching")
        mreq = struct.pack('4s4s', socket.inet_aton("239.17.191.126"), socket.inet_aton(interfaceIp))
        self.sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        self.sock.setblocking(False)
        
        self.socketThread = threading.Thread(target=self.discoveryThread)
        self.socketThread.start()

        self.selection = None
        while not self.selection:
            s = input()
            try:
                i = int(s)
            except ValueError:
                print("invalid index")
            else:
                
                if i < len(self.discovered):
                    self.selection = i
                    break
                else: print("invalid index")
                
        print("closing discovery socket")
        
        self.sock.close()
        if self.socketThread.is_alive():
            self.socketThread.join()
        
        print("joining world")
        addr, data = self.discovered[self.selection]
        addr, _ = addr
        print(addr,self.portReceive, self.portSend)
        self.world = networkableWorld(addr,self.portReceive, self.portSend,data["id"])
        self.world.run()
    def printDiscovered(self):
        mk=""
        for index, obj in enumerate(self.discovered):
            addr, data = obj
            address, port = addr
            mk += str(index) + "> " + data["name"] + " at " + str(address) + ":" + str(port) + "\n"
        print("\n----------------\n",mk[:-2],"\nindex> ",end="")


    def discoveryThread(self):
        print("starting search")
        while True:
            try:
                data, addr = self.sock.recvfrom(1024)
            except BlockingIOError:
                pass
            except OSError:
                break
            else:
                # print(f"received data from {addr}")
                if data[:29] == bytes("PyBlockWorld-Server-Discovery","utf-8"):
                    parsed = json.loads(str(data[29:],"utf-8"))
                    d=(addr,parsed)
                    if d not in self.discovered:
                        self.discovered.append(d)
                        self.printDiscovered()


if __name__=="__main__":
    d = serverDiscovery()


