from pydantic import BaseModel, ConfigDict, Field
class ORM(BaseModel): model_config=ConfigDict(from_attributes=True)
class Login(BaseModel): email:str; password:str; tenant_code:str
class Refresh(BaseModel): refresh_token:str
class ConnectionIn(BaseModel): name:str; database_type:str="postgresql"; host:str; port:int=5432; database_name:str; username:str; password:str=Field(min_length=1); ssl_enabled:bool=False; connection_options:dict={}
class ConnectionOut(ORM): id:str; name:str; database_type:str; host:str; port:int; database_name:str; username:str; ssl_enabled:bool; status:str; schema_sync_status:str
class KnowledgeBaseIn(BaseModel): name:str; description:str|None=None; chunking_config:dict={"size":700,"overlap":100}
class ConversationIn(BaseModel): title:str|None=None; database_connection_ids:list[str]=[]; knowledge_base_ids:list[str]=[]
class ChatIn(BaseModel): conversation_id:str; message:str=Field(min_length=1,max_length=10000); database_connection_ids:list[str]=[]; knowledge_base_ids:list[str]=[]; stream:bool=False
class PermissionIn(BaseModel): user_id:str|None=None; role_id:str|None=None; table_id:str; can_read:bool=True; row_filter:dict={}; columns:dict[str,dict]={}
class UserIn(BaseModel): email:str; full_name:str|None=None; password:str=Field(min_length=8); is_tenant_admin:bool=False
class RoleIn(BaseModel): name:str; description:str|None=None
