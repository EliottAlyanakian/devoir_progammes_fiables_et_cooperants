import hashlib
import secrets
from typing import Annotated

from fastapi import Cookie, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlmodel import Field, Relationship, Session, SQLModel, create_engine, select

app: FastAPI = FastAPI()
templates = Jinja2Templates(directory="templates")

sqlite_url = "sqlite:///store.db"
engine = create_engine(
    sqlite_url,
    connect_args={"check_same_thread": False},
)

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    password_hash: str
    messages: list["ChatMessage"] = Relationship(back_populates="user")
    sessions: list["UserSession"] = Relationship(back_populates="user")
    rooms_owned: list["ChatRoom"] = Relationship(back_populates="owner")
    accesses: list["RoomAccess"] = Relationship(back_populates="user")

class UserSession(SQLModel, table=True):
    token: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship(back_populates="sessions")


class ChatRoom(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
    owner_id: int = Field(foreign_key="user.id")    
    owner: "User" = Relationship(back_populates="rooms_owned")
    messages: list["ChatMessage"] = Relationship(back_populates="room")
    accesses: list["RoomAccess"] = Relationship(back_populates="room")
    

class RoomAccess(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    room_id: int = Field(foreign_key="chatroom.id")
    user_id: int = Field(foreign_key="user.id")
    user: "User" = Relationship(back_populates="accesses")
    room: ChatRoom = Relationship(back_populates="accesses")


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    message: str
    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship(back_populates="messages")
    room_id: int | None = Field(default=None, foreign_key="chatroom.id")
    room: ChatRoom | None = Relationship(back_populates="messages")


class Login_Register_Data(SQLModel):
    name: str
    password: str


class MessageIn(SQLModel):
    message: str

class MessageOut(SQLModel):
    name: str
    message: str

# The response returned by the polling endpoint.
class PollResponse(SQLModel):
    messages: list[MessageOut]


# Small response model used after a message is accepted.
class SendResponse(SQLModel):
    ok: bool

class AllowUserIn(SQLModel):
    name: str



def create_db_and_tables():
    SQLModel.metadata.create_all(engine)

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def create_session_token():
    #génére un jeton aléatoire(chaîne de caractères hexadécimaux)
    return secrets.token_hex(20)

def get_current_user(session_token):
    with Session(engine) as session:
        statement = select(UserSession).where(UserSession.token == session_token)
        user_session = session.exec(statement).first()
        if user_session!=None:
            return user_session.user
    return None

#helper étape 9 pour trouver une room par son nom
def get_room_by_name(name: str, session: Session):
    statement = select(ChatRoom).where(ChatRoom.name == name)
    return session.exec(statement).first()

#helper étape 10 pour vérifier si un utilisateur a accès à une room
def can_use_room(user: User, room: ChatRoom, session: Session):
    if room.owner_id == user.id:
        return True
    statement = select(RoomAccess).where(RoomAccess.user_id == user.id, RoomAccess.room_id == room.id)
    access = session.exec(statement).first()
    if access==None:
        return False
    return True




@app.on_event("startup")
def on_startup():
    create_db_and_tables()



@app.get("/chat", response_class=HTMLResponse)
async def chat(request: Request, session_token: Annotated[str | None, Cookie()] = None):
    # Étape 17 : Vérifier l'authentification
    user = get_current_user(session_token)
    if user==None:
        # Redirection si non connecté
        return RedirectResponse(url="/login")
    
    return templates.TemplateResponse(
        request=request,
        name="chat_1.html",
        context={"user_name": user.name}
    )

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="login_0.html",
        context={}
    )

@app.get("/chat/{room_name}", response_class=HTMLResponse)
async def chat_room_page(room_name: str, request: Request, session_token: Annotated[str | None, Cookie()] = None):
    user = get_current_user(session_token)
    if user == None:
        return RedirectResponse(url="/login")

    with Session(engine) as session:
        room = get_room_by_name(room_name, session)
        
        is_owner = False
        allowed = False

        if room == None:
            room = ChatRoom(name=room_name, owner_id=user.id)
            session.add(room)
            session.commit()
            is_owner = True
            allowed = True
        else:
            if room.owner_id == user.id:
                is_owner = True
                allowed = True
            elif can_use_room(user, room, session):
                is_owner = False
                allowed = True
            else:
                allowed = False

        return templates.TemplateResponse(
            request=request,
            name="chat_2.html",
            context={
                "user_name": user.name, 
                "room_name": room_name,
                "is_owner": is_owner,
                "allowed": allowed 
            }
        )
@app.post("/login")
async def login(auth_data: Login_Register_Data, response: Response):
    with Session(engine) as session:
    #Trouver l'utilisateur par son nom
        user = session.exec(select(User).where(User.name == auth_data.name)).first()

    #Vérifier le mdp
        if user == None or user.password_hash != hash_password(auth_data.password):
            raise HTTPException(status_code=400, detail="Nom ou mot de passe incorrect")
        
    #créer un jeton et enregistrer la session
        token = create_session_token()
        new_session = UserSession(token=token, user_id=user.id)
        session.add(new_session)
        session.commit()
        
        response.set_cookie(key="session_token", value=token)
        return {"ok": True} 
    
@app.post("/register")
async def register(auth_data: Login_Register_Data, response: Response):
    with Session(engine) as session:
        existing_user = session.exec(select(User).where(User.name == auth_data.name)).first()
        if existing_user:
            raise HTTPException(status_code=400 ,detail="Ce nom est déjà utilisé")
        new_user = User(name=auth_data.name, password_hash=hash_password(auth_data.password))
        session.add(new_user)
        session.commit()

        token = create_session_token()
        new_session = UserSession(token=token, user_id=new_user.id)
        session.add(new_session)
        session.commit()
        
        response.set_cookie(key="session_token", value=token)
        return {"ok": True}

@app.get("/poll")
async def poll(session_token: Annotated[str | None, Cookie()] = None):
    # seul un membre connecté peut lire les messages
    if not get_current_user(session_token):
        raise HTTPException(status_code=401,detail="Non authentifié")
        
    with Session(engine) as session:
        statement = select(ChatMessage).where(ChatMessage.room_id == None).order_by(ChatMessage.id)
        results = session.exec(statement).all()
        
        # liste nom + texte
        messages_to_return = []
        for m in results:
            messages_to_return.append({
                "name": m.user.name, 
                "message": m.message
            })
            
        return {"messages": messages_to_return}
    
@app.get("/poll/{room_name}")
async def poll_room(room_name: str, session_token: Annotated[str | None, Cookie()] = None):
    user = get_current_user(session_token)
    if user == None:
        raise HTTPException(status_code=401)
        
    with Session(engine) as session:
        room = get_room_by_name(room_name, session)
        if room == None or not can_use_room(user, room, session):
            raise HTTPException(status_code=401)
        
        statement = select(ChatMessage).where(ChatMessage.room_id == room.id).order_by(ChatMessage.id)
        results = session.exec(statement).all()
        
        messages_to_return = []
        for m in results:
            messages_to_return.append({"name": m.user.name, "message": m.message})
            
        return {"messages": messages_to_return}



@app.post("/send")
async def send(data: MessageIn, session_token: Annotated[str | None, Cookie()] = None):
    user = get_current_user(session_token)
    if user==None:
        raise HTTPException(status_code=401, detail="Non authentifié")
    
    with Session(engine) as session:
        new_msg = ChatMessage(message=data.message, user_id=user.id)
        session.add(new_msg)
        session.commit()
    
    return {"ok": True}

@app.post("/send/{room_name}")
async def send_room(room_name: str, data: MessageIn, session_token: Annotated[str | None, Cookie()] = None):
    user = get_current_user(session_token)
    if user == None:
        raise HTTPException(status_code=401)
        
    with Session(engine) as session:
        room = get_room_by_name(room_name, session)
        if room == None or not can_use_room(user, room, session):
            raise HTTPException(status_code=401)
    
        new_msg = ChatMessage(message=data.message, user_id=user.id, room_id=room.id)
        session.add(new_msg)
        session.commit()
        
    return {"ok": True}



# Étape 16 : 
@app.post("/rooms/{room_name}/allow")
async def allow_user(room_name: str, data: AllowUserIn, session_token: Annotated[str | None, Cookie()] = None):
    user = get_current_user(session_token)
    if user == None:
        raise HTTPException(status_code=401)
        
    with Session(engine) as session:
        room = get_room_by_name(room_name, session)
        if room == None or room.owner_id != user.id:
            raise HTTPException(status_code=401)
        target_user = session.exec(select(User).where(User.name == data.name)).first()
        
        if target_user == None:
            raise HTTPException(status_code=404, detail="Cet utilisateur n'existe pas")
        new_access = RoomAccess(user_id=target_user.id, room_id=room.id)
        session.add(new_access)
        session.commit()
            
    return {"ok": True}

