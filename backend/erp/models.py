import uuid
from django.db import models
from django.db.models import Q, F
from django.contrib.auth.models import AbstractUser

def image_path(instance, filename):
    business = getattr(instance,'negocio_id',None) or 'plataforma'
    return f'{business}/{uuid.uuid4().hex}.webp'

class Negocio(models.Model):
    nombre = models.CharField(max_length=150)
    nit = models.CharField(max_length=30)
    direccion = models.CharField(max_length=250,blank=True)
    telefono = models.CharField(max_length=30,blank=True)
    correo = models.EmailField(blank=True)
    logo = models.ImageField(upload_to=image_path,blank=True)
    mensaje_ticket = models.CharField(max_length=250,default='Gracias por su compra.')
    activo = models.BooleanField(default=True)
    siguiente_venta = models.PositiveBigIntegerField(default=1)
    siguiente_credito = models.PositiveBigIntegerField(default=1)
    creado = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table='negocios'
        ordering=['-id']

class Usuario(AbstractUser):
    negocio = models.ForeignKey(Negocio,on_delete=models.PROTECT,null=True,blank=True)
    nombre = models.CharField(max_length=150)
    rol = models.CharField(max_length=20,choices=[(r,r) for r in ['superadmin','administrador','auditor','estandar']],default='estandar')
    permisos = models.JSONField(default=list)
    foto = models.ImageField(upload_to=image_path,blank=True)
    cambiar_password = models.BooleanField(default=True)
    class Meta:
        db_table='usuarios'
        constraints=[models.CheckConstraint(condition=Q(rol='superadmin',negocio__isnull=True)|(~Q(rol='superadmin')&Q(negocio__isnull=False)),name='usuario_ambito_valido')]

class TenantModel(models.Model):
    negocio = models.ForeignKey(Negocio,on_delete=models.PROTECT)
    creado = models.DateTimeField(auto_now_add=True)
    class Meta:
        abstract=True

class Categoria(TenantModel):
    nombre = models.CharField(max_length=100)
    padre = models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='hijas')
    activo = models.BooleanField(default=True)
    class Meta:
        db_table='categorias'
        ordering=['nombre','id']
        constraints=[models.UniqueConstraint(fields=['negocio','nombre'],name='categoria_nombre_negocio')]

class Producto(TenantModel):
    sku = models.CharField(max_length=50)
    codigo_barras = models.CharField(max_length=80,blank=True)
    nombre = models.CharField(max_length=180)
    descripcion = models.TextField(blank=True,max_length=2000)
    marca = models.CharField(max_length=100,blank=True)
    categoria = models.ForeignKey(Categoria,on_delete=models.PROTECT)
    precio = models.DecimalField(max_digits=12,decimal_places=2)
    minimo = models.PositiveIntegerField(default=5)
    unidad = models.CharField(max_length=30,default='Unidad')
    imagen = models.ImageField(upload_to=image_path,blank=True)
    activo = models.BooleanField(default=True)
    class Meta:
        db_table='productos'
        ordering=['nombre','id']
        constraints=[models.UniqueConstraint(fields=['negocio','sku'],name='sku_negocio'),models.CheckConstraint(condition=Q(precio__gte=0),name='precio_no_negativo')]
        indexes=[models.Index(fields=['negocio','activo','nombre'])]

class Contacto(TenantModel):
    tipo = models.CharField(max_length=15,choices=[('cliente','Cliente'),('proveedor','Proveedor')])
    nombre = models.CharField(max_length=180)
    nit = models.CharField(max_length=30,default='CF')
    telefono = models.CharField(max_length=30,blank=True)
    correo = models.EmailField(blank=True)
    direccion = models.CharField(max_length=250,blank=True)
    activo = models.BooleanField(default=True)
    class Meta:
        db_table='contactos'
        ordering=['nombre','id']

class Compra(TenantModel):
    proveedor = models.ForeignKey(Contacto,on_delete=models.PROTECT)
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT)
    referencia = models.CharField(max_length=80)
    total = models.DecimalField(max_digits=14,decimal_places=2)
    clave = models.UUIDField()
    huella = models.CharField(max_length=64)
    class Meta:
        db_table='compras'
        ordering=['-id']
        constraints=[models.UniqueConstraint(fields=['negocio','clave'],name='compra_clave'),models.UniqueConstraint(fields=['negocio','proveedor','referencia'],name='compra_referencia')]

class Lote(TenantModel):
    producto = models.ForeignKey(Producto,on_delete=models.PROTECT,related_name='lotes')
    compra = models.ForeignKey(Compra,null=True,on_delete=models.PROTECT,related_name='lotes')
    cantidad_inicial = models.PositiveIntegerField()
    disponible = models.PositiveIntegerField()
    costo = models.DecimalField(max_digits=12,decimal_places=2)
    class Meta:
        db_table='lotes'
        ordering=['creado','id']
        constraints=[models.CheckConstraint(condition=Q(disponible__lte=F('cantidad_inicial')),name='disponible_maximo'),models.CheckConstraint(condition=Q(costo__gte=0),name='costo_no_negativo')]
        indexes=[models.Index(fields=['negocio','producto','creado'])]

class Caja(TenantModel):
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT)
    apertura = models.DecimalField(max_digits=12,decimal_places=2)
    cierre = models.DateTimeField(null=True)
    contado = models.DecimalField(max_digits=12,decimal_places=2,null=True)
    esperado = models.DecimalField(max_digits=12,decimal_places=2,null=True)
    diferencia = models.DecimalField(max_digits=12,decimal_places=2,null=True)
    nota = models.CharField(max_length=300,blank=True)
    class Meta:
        db_table='cajas'
        ordering=['-id']

class Venta(TenantModel):
    numero = models.PositiveBigIntegerField()
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT)
    caja = models.ForeignKey(Caja,on_delete=models.PROTECT)
    cliente = models.ForeignKey(Contacto,null=True,on_delete=models.PROTECT)
    cliente_nombre = models.CharField(max_length=180)
    cliente_nit = models.CharField(max_length=30)
    emisor = models.JSONField()
    total = models.DecimalField(max_digits=14,decimal_places=2)
    costo_total = models.DecimalField(max_digits=14,decimal_places=2)
    metodo = models.CharField(max_length=15,choices=[(r,r) for r in ['efectivo','tarjeta','transferencia']])
    recibido = models.DecimalField(max_digits=14,decimal_places=2)
    cambio = models.DecimalField(max_digits=14,decimal_places=2)
    estado = models.CharField(max_length=12,default='emitida',choices=[('emitida','Emitida'),('anulada','Anulada')])
    clave = models.UUIDField()
    huella = models.CharField(max_length=64)
    class Meta:
        db_table='ventas'
        ordering=['-id']
        constraints=[models.UniqueConstraint(fields=['negocio','numero'],name='venta_numero'),models.UniqueConstraint(fields=['negocio','clave'],name='venta_clave')]
        indexes=[models.Index(fields=['negocio','creado'])]

class DetalleVenta(models.Model):
    venta = models.ForeignKey(Venta,on_delete=models.PROTECT,related_name='lineas')
    producto = models.ForeignKey(Producto,on_delete=models.PROTECT)
    nombre = models.CharField(max_length=180)
    sku = models.CharField(max_length=50)
    cantidad = models.PositiveIntegerField()
    precio = models.DecimalField(max_digits=12,decimal_places=2)
    subtotal = models.DecimalField(max_digits=14,decimal_places=2)
    class Meta:
        db_table='detalle_ventas'

class Consumo(models.Model):
    detalle = models.ForeignKey(DetalleVenta,on_delete=models.PROTECT)
    lote = models.ForeignKey(Lote,on_delete=models.PROTECT)
    cantidad = models.PositiveIntegerField()
    costo = models.DecimalField(max_digits=12,decimal_places=2)
    class Meta:
        db_table='consumos_lotes'

class NotaCredito(TenantModel):
    venta = models.OneToOneField(Venta,on_delete=models.PROTECT,related_name='nota_credito')
    numero = models.PositiveBigIntegerField()
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT)
    motivo = models.CharField(max_length=500)
    reintegrar = models.BooleanField()
    total = models.DecimalField(max_digits=14,decimal_places=2)
    caja_reembolso = models.ForeignKey(Caja,null=True,on_delete=models.PROTECT)
    class Meta:
        db_table='notas_credito'
        constraints=[models.UniqueConstraint(fields=['negocio','numero'],name='credito_numero')]

class Movimiento(TenantModel):
    producto = models.ForeignKey(Producto,on_delete=models.PROTECT)
    lote = models.ForeignKey(Lote,on_delete=models.PROTECT)
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT)
    cantidad = models.IntegerField()
    tipo = models.CharField(max_length=20)
    referencia = models.CharField(max_length=100)
    motivo = models.CharField(max_length=500,blank=True)
    class Meta:
        db_table='movimientos_inventario'
        ordering=['-id']

class Auditoria(models.Model):
    negocio = models.ForeignKey(Negocio,on_delete=models.PROTECT,null=True)
    usuario = models.ForeignKey(Usuario,on_delete=models.PROTECT,null=True)
    accion = models.CharField(max_length=100)
    entidad = models.CharField(max_length=80)
    objeto_id = models.CharField(max_length=40)
    detalle = models.JSONField(default=dict)
    creado = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table='auditoria'
        ordering=['-id']

class IntentoAcceso(models.Model):
    identificador = models.CharField(max_length=64,db_index=True)
    creado = models.DateTimeField(auto_now_add=True)
    class Meta:
        db_table='intentos_acceso'
