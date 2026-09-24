import logging
from django.db import IntegrityError
from django.core.exceptions import ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import exception_handler as base_handler
from rest_framework.response import Response
PERMISOS = {
 'productos.ver':'Consultar productos','productos.crear':'Crear productos','productos.editar':'Editar productos','productos.archivar':'Archivar productos',
 'categorias.gestionar':'Administrar categorías','inventario.ver':'Consultar inventario','inventario.ajustar':'Ajustar inventario',
 'compras.ver':'Consultar compras','compras.crear':'Registrar compras','contactos.ver':'Consultar contactos','contactos.gestionar':'Gestionar contactos',
 'ventas.ver':'Consultar historial de ventas','ventas.crear':'Registrar ventas','ventas.anular':'Anular ventas y emitir notas de crédito',
 'documentos.imprimir':'Imprimir y reimprimir','caja.operar':'Operar caja propia','caja.ver':'Consultar cajas','usuarios.gestionar':'Administrar usuarios',
 'negocio.editar':'Configurar negocio','auditoria.ver':'Consultar auditoría'}
RESTRINGIDOS={'usuarios.gestionar','negocio.editar','ventas.anular','inventario.ajustar','productos.archivar'}
BASE={'administrador':set(PERMISOS)-{'documentos.imprimir'},'auditor':{p for p in PERMISOS if p.endswith('.ver')},'estandar':{'productos.ver','contactos.ver','ventas.crear','caja.operar'},'superadmin':set()}
def efectivos(user):
    if not user.is_authenticated:return set()
    result=BASE.get(user.rol,set())|set(user.permisos or [])
    if user.rol=='estandar':result-=RESTRINGIDOS
    if user.rol=='auditor':result&=BASE['auditor']|{'documentos.imprimir'}
    return result&set(PERMISOS)
class Acceso(BasePermission):
    message='No tiene permiso para esta operación.'
    def has_permission(self,request,view):
        user=request.user
        if not user.is_authenticated or not user.is_active:return False
        if user.negocio_id and not user.negocio.activo:return False
        if user.cambiar_password and not getattr(view,'permite_password',False):
            self.message='Debe cambiar su contraseña temporal en Configuración.';return False
        if getattr(view,'solo_superadmin',False):return user.rol=='superadmin'
        if getattr(view,'cualquier_usuario',False):return True
        if not user.negocio_id or user.rol=='superadmin':return False
        permission=getattr(view,'permisos_accion',{}).get(getattr(view,'action',''),getattr(view,'permiso',None))
        return bool(set(permission if isinstance(permission,list) else [permission])&efectivos(user))
class Paginacion(PageNumberPagination):
    page_size=25
    page_size_query_param='page_size'
    max_page_size=100
class Headers:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):
        response=self.get_response(request)
        response['Referrer-Policy']='same-origin'
        response['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
        response['Content-Security-Policy']="default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        if request.path.startswith('/api/'):response['Cache-Control']='no-store'
        return response

def exception_handler(exc,context):
    if isinstance(exc,IntegrityError):return Response({'detail':'Conflicto con un registro existente.'},status=409)
    if isinstance(exc,ValidationError):return Response({'detail':exc.messages},status=400)
    response=base_handler(exc,context)
    if response is None:
        logging.getLogger(__name__).exception('Error ERP',exc_info=exc)
        return Response({'detail':'No se pudo completar la operación. Contacte al administrador.'},status=500)
    return response
