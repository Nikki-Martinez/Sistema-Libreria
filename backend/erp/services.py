"""Transacciones financieras y PEPS. MySQL bloquea el negocio para serializar escrituras."""
import hashlib
import json
import uuid
from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, NotFound
from .models import (Negocio, Producto, Contacto, Compra, Lote, Venta, DetalleVenta, Consumo, NotaCredito, Movimiento, Caja, Auditoria)
ZERO=Decimal('0.00')
def audit(actor,action,obj,detail=None,negocio=None):
    Auditoria.objects.create(usuario=actor,negocio=negocio or actor.negocio,accion=action,entidad=type(obj).__name__,objeto_id=str(obj.pk),detalle=detail or {})
def lock(actor):
    business=Negocio.objects.select_for_update().get(pk=actor.negocio_id)
    if not business.activo:raise ValidationError('Negocio suspendido.')
    return business
def get(model,business,pk,**filters):
    try:return model.objects.get(negocio=business,pk=pk,**filters)
    except model.DoesNotExist:raise NotFound('Registro no disponible en este negocio.')
def fingerprint(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,default=str).encode()).hexdigest()
def replay(model,actor,data):
    obj=model.objects.filter(negocio=actor.negocio,clave=data['clave']).first()
    if obj and (obj.usuario_id!=actor.pk or obj.huella!=fingerprint(data)):
        raise ValidationError('La clave de operación ya se usó con otros datos. Verifique el historial antes de iniciar otra operación.')
    return obj
def validate_lines(lines):
    if len({l['producto'] for l in lines})!=len(lines):raise ValidationError('Agrupe cada producto en una sola línea.')
def validate_total(total):
    if total>Decimal('999999999999.99'):raise ValidationError('El total excede el límite permitido.')
def move(actor,lot,quantity,kind,reference,reason=''):
    Movimiento.objects.create(negocio=actor.negocio,producto=lot.producto,lote=lot,usuario=actor,cantidad=quantity,tipo=kind,referencia=reference,motivo=reason)
def consume(actor,product,quantity,kind,reference,detail=None,reason=''):
    lots=list(Lote.objects.select_for_update().filter(negocio=actor.negocio,producto=product,disponible__gt=0).order_by('creado','id'))
    if sum(l.disponible for l in lots)<quantity:raise ValidationError(f'Existencias insuficientes: {product.nombre}.')
    cost=ZERO
    for lot in lots:
        if quantity==0:break
        take=min(quantity,lot.disponible);quantity-=take;lot.disponible-=take
        lot.save(update_fields=['disponible'])
        if detail:Consumo.objects.create(detalle=detail,lote=lot,cantidad=take,costo=lot.costo)
        move(actor,lot,-take,kind,reference,reason);cost+=take*lot.costo
    return cost
@transaction.atomic
def purchase(actor,data):
    business=lock(actor);existing=replay(Compra,actor,data)
    if existing:return existing
    validate_lines(data['lineas'])
    supplier=get(Contacto,business,data['proveedor'],tipo='proveedor',activo=True)
    total=sum((l['cantidad']*l['costo'] for l in data['lineas']),ZERO);validate_total(total)
    obj=Compra.objects.create(negocio=business,proveedor=supplier,usuario=actor,referencia=data['referencia'],total=total,clave=data['clave'],huella=fingerprint(data))
    for line in data['lineas']:
        product=get(Producto,business,line['producto'],activo=True)
        lot=Lote.objects.create(negocio=business,producto=product,compra=obj,cantidad_inicial=line['cantidad'],disponible=line['cantidad'],costo=line['costo'])
        move(actor,lot,line['cantidad'],'compra',f'C-{obj.pk}')
    audit(actor,'compra.recibida',obj,{'total':str(total)});return obj
@transaction.atomic
def sell(actor,data):
    business=lock(actor);existing=replay(Venta,actor,data)
    if existing:return existing
    validate_lines(data['lineas'])
    cash=Caja.objects.filter(negocio=business,usuario=actor,cierre__isnull=True).first()
    if not cash:raise ValidationError('Abra su caja antes de vender.')
    customer=get(Contacto,business,data['cliente'],tipo='cliente',activo=True) if data.get('cliente') else None
    items=[(get(Producto,business,l['producto'],activo=True),l['cantidad']) for l in data['lineas']]
    total=sum((p.precio*q for p,q in items),ZERO);validate_total(total)
    if total<=0:raise ValidationError('El total debe ser mayor a cero.')
    received=data['recibido'] if data['metodo']=='efectivo' else total
    if received<total:raise ValidationError('El efectivo recibido no cubre el total.')
    issuer={k:getattr(business,k) for k in ['nombre','nit','direccion','telefono','mensaje_ticket']}
    issuer['logo']=business.logo.name if business.logo else ''
    obj=Venta.objects.create(negocio=business,numero=business.siguiente_venta,usuario=actor,caja=cash,cliente=customer,cliente_nombre=customer.nombre if customer else 'Consumidor final',cliente_nit=customer.nit if customer else 'CF',emisor=issuer,total=total,costo_total=ZERO,metodo=data['metodo'],recibido=received,cambio=received-total,clave=data['clave'],huella=fingerprint(data))
    for product,quantity in items:
        detail=DetalleVenta.objects.create(venta=obj,producto=product,nombre=product.nombre,sku=product.sku,cantidad=quantity,precio=product.precio,subtotal=product.precio*quantity)
        obj.costo_total+=consume(actor,product,quantity,'venta',f'V-{obj.numero:06}',detail)
    validate_total(obj.costo_total);obj.save(update_fields=['costo_total'])
    business.siguiente_venta+=1;business.save(update_fields=['siguiente_venta'])
    audit(actor,'venta.emitida',obj,{'numero':obj.numero,'total':str(total)});return obj
@transaction.atomic
def void(actor,pk,data):
    business=lock(actor);sale=get(Venta,business,pk)
    if sale.estado=='anulada':raise ValidationError('Esta venta ya fue anulada.')
    cash=None
    if sale.metodo=='efectivo':
        cash=Caja.objects.filter(negocio=business,usuario=actor,cierre__isnull=True).first()
        if not cash:raise ValidationError('Abra su caja para registrar el reembolso en efectivo.')
    credit=NotaCredito.objects.create(negocio=business,venta=sale,numero=business.siguiente_credito,usuario=actor,motivo=data['motivo'],reintegrar=data['reintegrar'],total=sale.total,caja_reembolso=cash)
    if data['reintegrar']:
        for used in Consumo.objects.filter(detalle__venta=sale):
            lot=Lote.objects.select_for_update().get(pk=used.lote_id,negocio=business)
            lot.disponible+=used.cantidad;lot.save(update_fields=['disponible'])
            move(actor,lot,used.cantidad,'devolucion',f'NC-{credit.numero:06}',data['motivo'])
    sale.estado='anulada';sale.save(update_fields=['estado'])
    business.siguiente_credito+=1;business.save(update_fields=['siguiente_credito'])
    audit(actor,'venta.anulada',sale,{'nota_credito':credit.numero,**data});return sale
@transaction.atomic
def adjust(actor,data):
    business=lock(actor);product=get(Producto,business,data['producto'],activo=True)
    reference=f'A-{uuid.uuid4().hex[:12]}'
    if data['cantidad']>0:
        lot=Lote.objects.create(negocio=business,producto=product,cantidad_inicial=data['cantidad'],disponible=data['cantidad'],costo=data['costo'])
        move(actor,lot,data['cantidad'],'ajuste',reference,data['motivo'])
    else:consume(actor,product,-data['cantidad'],'ajuste',reference,reason=data['motivo'])
    audit(actor,'inventario.ajustado',product,{'cantidad':data['cantidad'],'motivo':data['motivo']})
def cash_expected(cash):
    sales=cash.venta_set.filter(metodo='efectivo').aggregate(t=Sum('total'))['t'] or ZERO
    credits=cash.notacredito_set.aggregate(t=Sum('total'))['t'] or ZERO
    return cash.apertura+sales-credits
@transaction.atomic
def open_cash(actor,amount):
    business=lock(actor)
    if Caja.objects.filter(negocio=business,usuario=actor,cierre__isnull=True).exists():raise ValidationError('Ya tiene una caja abierta.')
    cash=Caja.objects.create(negocio=business,usuario=actor,apertura=amount)
    audit(actor,'caja.abierta',cash,{'apertura':str(amount)});return cash
@transaction.atomic
def close_cash(actor,pk,amount,note):
    business=lock(actor);cash=get(Caja,business,pk,usuario=actor)
    if cash.cierre:raise ValidationError('Esta caja ya está cerrada.')
    cash.esperado=cash_expected(cash);cash.contado=amount;cash.diferencia=amount-cash.esperado;cash.nota=note;cash.cierre=timezone.now();cash.save()
    audit(actor,'caja.cerrada',cash,{'esperado':str(cash.esperado),'diferencia':str(cash.diferencia)});return cash
