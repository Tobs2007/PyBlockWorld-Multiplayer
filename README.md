PyBlockWorld Multiplayer
=
this project implements a multiplayer in PyBlockWorld.

*Server*
----
- untested on windows, will probably not work.
- at least python v3.12
- to install requirements:

```bash
# move to server directory
$ cd server

# make virtual enviroment
$ python -m venv .venv

# source the virtual enviroment
$ . ./.venv/bin/activate

# install dependencies from requirements.txt
$ pip install -r requirements.txt

# run server
$ python server.py
```

*Client*
----
- works best on linux, with ocasional connection problems due to weird handeling of multicast on windows.
- at least python v3.12
- to install requirements:

```bash
# move to client directory
$ cd client

# make virtual enviroment
$ python -m venv .venv

# source the virtual enviroment
$ . ./.venv/bin/activate

# install dependencies from requirements.txt
$ pip install -r requirements.txt

# run server
$ python client.py
```