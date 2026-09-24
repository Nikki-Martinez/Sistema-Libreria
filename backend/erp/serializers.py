from io import BytesIO
from PIL import Image, UnidentifiedImageError
from django.core.files.base import ContentFile
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .models import Negocio,Usuario,Categoria,Producto,Contacto,Lote,Compra,Venta,DetalleVenta,NotaCredito,Caja,Movimiento,Auditoria
from .security import PERMISOS,RESTRINGIDOS,efectivos
class SafeImage(serializers.ImageField):
    def to_internal_value(self,data):
        if data.size>3*1024*1024:raise serializers.ValidationError('Máximo 3 MB por imagen.')
        try:
            im=Image.open(data)
            if im.width*im.height>16000000:raise serializers.ValidationError('Máximo 16 megapíxeles.')
            im.load();im.thumbnail((1200,1200));out=BytesIO();im.convert('RGB').save(out,'WEBP',quality=85)
            return ContentFile(out.getvalue(),name='imagen.webp')
        except (UnidentifiedImageError,OSError,Image.DecompressionBombError):raise serializers.ValidationError('Imagen JPG, PNG o WebP inválida.')
class NegocioSerializer(serializers.ModelSerializer):
    logo=SafeImage(required=False)
    class Meta:
        model=Negocio
        fields=['id','nombre','nit','direccion','telefono','correo','logo','mensaje_ticket','activo','creado']
        read_only_fields=['id','activo','creado']
class PerfilSerializer(serializers.ModelSerializer):
    foto=SafeImage(required=False)
    negocio_nombre=serializers.CharField(source='negocio.nombre',read_only=True,default='Plataforma')
    permisos_efectivos=serializers.SerializerMethodField()
    class Meta:
        model=Usuario
        fields=['id','username','email','nombre','foto','rol','negocio','negocio_nombre','permisos_efectivos','cambiar_password','date_joined']
        read_only_fields=['id','username','email','rol','negocio','cambiar_password','date_joined']
    def get_permisos_efectivos(self,obj):return sorted(efectivos(obj))
class UsuarioSerializer(serializers.ModelSerializer):
    password=serializers.CharField(write_only=True,required=False,trim_whitespace=False,max_length=128)
    class Meta:
        model=Usuario
        fields=['id','username','email','nombre','rol','permisos','is_active','password','cambiar_password','date_joined']
        read_only_fields=['id','cambiar_password','date_joined']
    def validate(self,data):
        role=data.get('rol',self.instance.rol if self.instance else 'estandar')
        perms=data.get('permisos',self.instance.permisos if self.instance else [])
        if role=='superadmin':raise serializers.ValidationError('No puede crear un propietario desde un negocio.')
        if not isinstance(perms,list) or any(not isinstance(p,str) or p not in PERMISOS for p in perms):raise serializers.ValidationError('Permisos desconocidos.')
        if role=='estandar' and set(perms)&RESTRINGIDOS:raise serializers.ValidationError('Estos permisos requieren administrador.')
        if role=='auditor' and any(not p.endswith('.ver') and p!='documentos.imprimir' for p in perms):raise serializers.ValidationError('El auditor solo puede consultar e imprimir si se autoriza.')
        if not self.instance and not data.get('password'):raise serializers.ValidationError('Ingrese una contraseña temporal.')
        if 'password' in data:validate_password(data['password'],self.instance or Usuario(username=data.get('username','')))
        if self.instance:
            if data.get('username',self.instance.username)!=self.instance.username:raise serializers.ValidationError('El usuario de acceso es inmutable.')
            if self.instance.pk==self.context['request'].user.pk and (role!=self.instance.rol or data.get('is_active') is False):raise serializers.ValidationError('No puede cambiar su propio rol ni desactivarse.')
        return data
    def create(self,data):
        password=data.pop('password');obj=Usuario(**data);obj.set_password(password);obj.save();return obj
    def update(self,obj,data):
        password=data.pop('password',None)
        if password:obj.set_password(password);obj.cambiar_password=True
        return super().update(obj,data)
class CategoriaSerializer(serializers.ModelSerializer):
    class Meta:
        model=Categoria
        fields=['id','nombre','padre','activo']
    def validate(self,data):
        parent=data.get('padre',self.instance.padre if self.instance else None)
        if parent and (parent.negocio_id!=self.context['request'].user.negocio_id or parent.padre_id or not parent.activo):raise serializers.ValidationError('Seleccione una categoría principal activa del negocio.')
        if self.instance and parent and (parent.pk==self.instance.pk or self.instance.hijas.exists()):raise serializers.ValidationError('No se permiten ciclos ni tercer nivel.')
        if self.instance and data.get('activo') is False and self.instance.hijas.filter(activo=True).exists():raise serializers.ValidationError('Archive primero las subcategorías.')
        return data
class ProductoSerializer(serializers.ModelSerializer):
    precio=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
    imagen=SafeImage(required=False)
    stock=serializers.IntegerField(read_only=True,default=0)
    categoria_nombre=serializers.CharField(source='categoria.nombre',read_only=True)
    class Meta:
        model=Producto
        fields=['id','sku','codigo_barras','nombre','descripcion','marca','categoria','categoria_nombre','precio','minimo','unidad','imagen','activo','stock']
        read_only_fields=['id','activo']
    def validate_categoria(self,value):
        if value.negocio_id!=self.context['request'].user.negocio_id or not value.activo or (value.padre_id and not value.padre.activo):raise serializers.ValidationError('Categoría no disponible.')
        return value
class ContactoSerializer(serializers.ModelSerializer):
    class Meta:
        model=Contacto
        fields=['id','tipo','nombre','nit','telefono','correo','direccion','activo']
    def validate_tipo(self,value):
        if self.instance and value!=self.instance.tipo:raise serializers.ValidationError('El tipo de contacto es inmutable.')
        return value
class LoteSerializer(serializers.ModelSerializer):
    producto_nombre=serializers.CharField(source='producto.nombre',read_only=True)
    class Meta:
        model=Lote
        fields=['id','producto','producto_nombre','compra','cantidad_inicial','disponible','costo','creado']
class CompraSerializer(serializers.ModelSerializer):
    lotes=LoteSerializer(many=True,read_only=True)
    proveedor_nombre=serializers.CharField(source='proveedor.nombre',read_only=True)
    class Meta:
        model=Compra
        fields=['id','referencia','proveedor','proveedor_nombre','total','creado','lotes']
class DetalleSerializer(serializers.ModelSerializer):
    class Meta:
        model=DetalleVenta
        fields=['id','producto','nombre','sku','cantidad','precio','subtotal']
class CreditoSerializer(serializers.ModelSerializer):
    class Meta:
        model=NotaCredito
        fields=['id','numero','motivo','reintegrar','total','creado']
class VentaSerializer(serializers.ModelSerializer):
    lineas=DetalleSerializer(many=True,read_only=True)
    nota_credito=CreditoSerializer(read_only=True)
    usuario_nombre=serializers.CharField(source='usuario.nombre',read_only=True)
    class Meta:
        model=Venta
        fields=['id','numero','creado','cliente_nombre','cliente_nit','emisor','total','metodo','recibido','cambio','estado','usuario_nombre','lineas','nota_credito']
class CajaSerializer(serializers.ModelSerializer):
    usuario_nombre=serializers.CharField(source='usuario.nombre',read_only=True)
    class Meta:
        model=Caja
        fields=['id','usuario','usuario_nombre','apertura','creado','cierre','contado','esperado','diferencia','nota']
class MovimientoSerializer(serializers.ModelSerializer):
    producto_nombre=serializers.CharField(source='producto.nombre',read_only=True)
    usuario_nombre=serializers.CharField(source='usuario.nombre',read_only=True)
    class Meta:
        model=Movimiento
        fields=['id','producto','producto_nombre','lote','cantidad','tipo','referencia','motivo','usuario_nombre','creado']
class AuditoriaSerializer(serializers.ModelSerializer):
    usuario_nombre=serializers.CharField(source='usuario.nombre',read_only=True)
    class Meta:
        model=Auditoria
        fields=['id','usuario_nombre','accion','entidad','objeto_id','detalle','creado']
class LineaEntrada(serializers.Serializer):
    producto=serializers.IntegerField(min_value=1)
    cantidad=serializers.IntegerField(min_value=1,max_value=100000)
class LineaCompra(LineaEntrada):
    costo=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0)
class CompraEntrada(serializers.Serializer):
    clave=serializers.UUIDField()
    proveedor=serializers.IntegerField(min_value=1)
    referencia=serializers.CharField(max_length=80)
    lineas=LineaCompra(many=True,min_length=1,max_length=100)
class VentaEntrada(serializers.Serializer):
    clave=serializers.UUIDField()
    cliente=serializers.IntegerField(min_value=1,allow_null=True,default=None)
    metodo=serializers.ChoiceField(choices=['efectivo','tarjeta','transferencia'])
    recibido=serializers.DecimalField(max_digits=14,decimal_places=2,min_value=0)
    lineas=LineaEntrada(many=True,min_length=1,max_length=100)
class AnulacionEntrada(serializers.Serializer):
    motivo=serializers.CharField(min_length=10,max_length=500)
    reintegrar=serializers.BooleanField()
class AjusteEntrada(serializers.Serializer):
    producto=serializers.IntegerField(min_value=1)
    cantidad=serializers.IntegerField(min_value=-100000,max_value=100000)
    costo=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=0,required=False)
    motivo=serializers.CharField(min_length=10,max_length=500)
    def validate(self,data):
        if data['cantidad']==0 or (data['cantidad']>0 and 'costo' not in data):raise serializers.ValidationError('Ingrese una cantidad distinta de cero y el costo de ingreso.')
        return data
