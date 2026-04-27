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

class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    password_hash: str
    messages: list["ChatMessage"] = Relationship(back_populates="user")
    sessions: list["UserSession"] = Relationship(back_populates="user")

class UserSession(SQLModel, table=True):
    token: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship(back_populates="sessions")


class ChatMessage(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    message: str
    user_id: int = Field(foreign_key="user.id")
    user: User | None = Relationship(back_populates="messages")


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
        statement = select(ChatMessage).order_by(ChatMessage.id)
        results = session.exec(statement).all()
        
        # liste nom + texte
        messages_to_return = []
        for m in results:
            messages_to_return.append({
                "name": m.user.name, 
                "message": m.message
            })
            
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