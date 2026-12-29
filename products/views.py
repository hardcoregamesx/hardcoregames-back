import json
from datetime import date, timedelta

import requests
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.db import connection
from django.db.models import F, Sum, Min
from django.http import HttpResponse, JsonResponse, HttpResponseServerError
from django.core.cache import cache
from django.shortcuts import redirect
from django.utils.timezone import now
from django.db.models.functions import Lower
from django.views.decorators.csrf import csrf_exempt
from django.contrib.postgres.search import TrigramSimilarity
from unidecode import unidecode

from django.conf import settings
from products.AdapterEpaycoApi import AdapterEpaycoApi
from products.managePriceFile import ManegePricesFile
from products.models import Products, ShoppingCar, Licenses, Consoles, \
    TypeGames, GameDetail, ProductAccounts, SaleDetail, DaysForRentail, PriceForSuscription, TypeAccounts, \
    VariablesSistema, TypeSuscriptionAccounts, Transactions, Coupon, CouponRedemption
from products import planes, emails_planes, alegra, alianzas, referrals
from products import cambios
from products.productSerializers import ProductsSerializer, ProductSerializer, ShoppingCarSerializer, \
    SerializerForTypes, SerializerGameDetail, SerializerForConsole, SerializerSales, SerializerLicencesName, \
    SerializerDaysForRentail, SerializerPriceSuscriptionProduct, SerializerForVariables
from users.models import User_Customized
from rewards.models import PointTransaction, PrizeClaim
from membership.models import YoutubeMembershipLink, MembershipDiscountLog
from utils.SendEmail import SendEmail
from utils.getJsonFromRequest import GetJsonFromRequest
from django.http import JsonResponse
from django.core.cache import cache
import datetime
import hashlib
import logging
import base64
import hmac
import secrets
import threading
import jwt
import os
import time

logger = logging.getLogger(__name__)


def _get_verified_jwt_user(request):
    """Verifica el Bearer token que ya manda el frontend (emitido por
    FastAPI, mismo auth_user compartido). Devuelve (user_id, is_superuser),
    o (None, False) si no hay token o no es válido.

    Django y FastAPI usan SECRET_KEY distintos, así que la verificación se
    hace contra FASTAPI_JWT_SECRET_KEY (copia explícita de ese secreto en el
    env de Django) en vez de intentar reusar settings.SECRET_KEY.
    """
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None, False
    token = auth_header[len('Bearer '):].strip()
    secret = getattr(settings, 'FASTAPI_JWT_SECRET_KEY', None)
    if not secret or not token:
        return None, False
    try:
        payload = jwt.decode(token, secret, algorithms=['HS256'])
    except jwt.InvalidTokenError:
        return None, False
    return payload.get('user_id'), bool(payload.get('is_superuser'))

def get_all_products(request):
    if request.method == "GET":
        size = request.GET.get('size')
        page = request.GET.get('page')
        cache_key = f"all_products_{size}_{page}"
        cached_data = cache.get(cache_key)

        if cached_data:
            return JsonResponse(cached_data)

        all_products = Products.objects.order_by("pk")
        count_rows = all_products.count()
        if size == "all":
            paginator = Paginator(all_products, 1 if count_rows == 0 else count_rows)
        else:
            paginator = Paginator(all_products, size)
        try:
            response = paginator.page(page)
        except PageNotAnInteger:
            response = paginator.page(1)
        except EmptyPage:
            response = paginator.page(paginator.num_pages)

        serializer = ProductSerializer(response, many=True)

        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'total_items': count_rows,
                   'code': '00', 'status': 200}
        for i in serializer.data:
            stock = GameDetail.objects.filter(producto=i['pk'],
                                              stock__gt=0).aggregate(Sum('stock'))['stock__sum']
            product_price = GameDetail.objects.filter(producto=i['pk'],
                                              stock__gt=0,
                                              licencia=1).first()
            i['stock'] = 0 if stock is None else stock
            i['price'] = 0 if product_price is None else product_price.precio
        cache.set(cache_key, payload)
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_favorite_products(request):
    if request.method == "GET":
        size = request.GET.get('size')
        page = request.GET.get('page')
        cache_key = f"favorite_products_{size}_{page}"
        cached_data = cache.get(cache_key)

        if cached_data:
            return JsonResponse(cached_data)
        all_products = Products.objects.filter().order_by('pk')
        count_rows = all_products.count()
        if size == "all":
            paginator = Paginator(all_products, 1 if count_rows == 0 else count_rows)
        else:
            paginator = Paginator(all_products, size)
        try:
            response = paginator.page(page)
        except PageNotAnInteger:
            response = paginator.page(1)
        except EmptyPage:
            response = paginator.page(paginator.num_pages)

        serializer = ProductSerializer(response, many=True)
        for i in serializer.data:
            stock = GameDetail.objects.filter(producto=i['pk'],
                                              stock__gt=0).aggregate(Sum('stock'))['stock__sum']
            product_price = get_lower_price(i['pk'])
            i['stock'] = 0 if stock is None else stock
            i['price'] = get_lowest_price_by_product(i['pk'])
        payload = {
            'message': 'Proceso exitoso',
            'data': serializer.data,
            'total_items': count_rows,
            'code': '00',
            'status': 200
        }
        cache.set(cache_key, payload)

        return JsonResponse(payload)


def get_featured_products(request):
    if request.method == "GET":
        size = request.GET.get('size')
        page = request.GET.get('page')
        cache_key = f"featured_products_{size}_{page}"
        cached_data = cache.get(cache_key)

        if cached_data:
            return JsonResponse(cached_data)
        all_products = Products.objects.filter(destacado=True).order_by('-pk')
        count_rows = all_products.count()
        if size == "all":
            paginator = Paginator(all_products, 1 if count_rows == 0 else count_rows)
        else:
            paginator = Paginator(all_products, size)
        try:
            response = paginator.page(page)
        except PageNotAnInteger:
            response = paginator.page(1)
        except EmptyPage:
            response = paginator.page(paginator.num_pages)

        serializer = ProductSerializer(response, many=True)
        for i in serializer.data:
            stock = GameDetail.objects.filter(producto=i['pk'],
                                              stock__gt=0).aggregate(Sum('stock'))['stock__sum']
            product_price = get_lower_price(i['pk'])
            i['stock'] = 0 if stock is None else stock
            i['price'] = 0 if product_price is None else product_price
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'total_items': count_rows,
                   'code': '00', 'status': 200}
        # Cache the result
        cache.set(cache_key, payload)
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_news_for_products(request):
    if request.method == "GET":
        size = request.GET.get('size')
        page = request.GET.get('page')
        cache_key = f"news_products_{size}_{page}"
        cached_data = cache.get(cache_key)

        if cached_data:
            return JsonResponse(cached_data)

        all_products = Products.objects.filter().order_by('-date_last_modified')
        count_rows = all_products.count()
        if size == "all":
            paginator = Paginator(all_products, 1 if count_rows == 0 else count_rows)
        else:
            paginator = Paginator(all_products, size)
        try:
            response = paginator.page(page)
        except PageNotAnInteger:
            response = paginator.page(1)
        except EmptyPage:
            response = paginator.page(paginator.num_pages)

        serializer = ProductSerializer(response, many=True)
        for i in serializer.data:
            stock = GameDetail.objects.filter(producto=i['pk'],
                                              stock__gt=0).aggregate(Sum('stock'))['stock__sum']
            product_price = get_lower_price(i['pk'])
            i['stock'] = 0 if stock is None else stock
            i['price'] = 0 if product_price is None else product_price
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'total_items': count_rows,
                   'code': '00', 'status': 200}
        # Cache the result
        cache.set(cache_key, payload)
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_products_by_id(request, id_product):
    if request.method == "GET":
        product = Products.objects.filter(pk=id_product)
        prices_game = (GameDetail.objects.filter(producto=id_product,precio__gt=0)
                       .first())
        if product.exists() and prices_game is not None:

            serializer = ProductSerializer(product, many=True)
            serializer.data[0]['precio_descuento'] = prices_game.precio_descuento
            serializer.data[0]['price'] = prices_game.precio
            serializer.data[0]['stock'] = GameDetail.objects.filter(producto=id_product,
                                                                    stock__gt=0).aggregate(Sum('stock'))['stock__sum']
            payload = {'message': 'proceso exitoso', 'data': serializer.data[0], 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def find_product_by_name(request, name_product):
    if request.method == "GET":
        if name_product and name_product.lower() != "null":
            normalized_name = unidecode(name_product.lower())  # Remove accents
            print(normalized_name)
            product = Products.objects.annotate(
                normalized_title=Lower("title")
            ).filter(
                normalized_title__icontains=normalized_name
            ) | Products.objects.annotate(
                normalized_title=Lower("title")
            ).filter(
                normalized_title__icontains=normalized_name.replace(" ", "")
            )

            if product.exists():
                serializer = ProductSerializer(product, many=True)
                payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
                return JsonResponse(payload, safe=False)

        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return JsonResponse(payload, safe=False)


def get_products_by_type_console(request, id_console):
    if request.method == "GET":
        console = Consoles.objects.filter(pk=id_console)
        product = Products.objects.filter(consola__in=console).exclude(consola__isnull=True)
        if product.exists():
            serializer = ProductSerializer(product, many=True)
            payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


@csrf_exempt
def filter_product(request, ):
    if request.method == "POST":
        json_request = json.loads(request.body)
        id_console = json_request['id_console']
        id_category = json_request['id_category']
        range_min = json_request['range_min'] or 0
        range_max = json_request['range_max'] or  0
        size = json_request['size']
        page = json_request['page']

        if id_console is not None and id_category is None and range_min is None and range_max is None:
            cache_key = f"filter_console_{size}_{page}_{id_console}"
            cached_data = cache.get(cache_key)

            if cached_data:
                return JsonResponse(cached_data)

            product = Products.objects.filter(consola=id_console)
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)

            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}

            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif id_console is None and id_category is not None and range_min is None and range_max is None:
            cache_key = f"filter_category_{size}_{page}_{id_category}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product = Products.objects.filter(tipo_juego=id_category).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'total_items': count_rows,
                       'code': '00',
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif (id_console is not None and id_category is not None and range_min is None and
              range_max is None):

            cache_key = f"filter_console_category_{size}_{page}_{id_console}_{id_category}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product = Products.objects.filter(consola=id_console, tipo_juego=id_category).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif (id_console is not None and id_category is not None and range_min is not None and
              range_max is not None):

            cache_key = f"filter_console_category_range_{size}_{page}_{id_console}_{id_category}_{range_min}_{range_max}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product_inventory = GameDetail.objects.filter(
                precio__gte=range_min,
                precio__lt=range_max
            ).values('producto')
            product = Products.objects.filter(consola=id_console,
                                              tipo_juego=id_category,
                                              pk__in=product_inventory
                                              ).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}

            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif (id_console is not None and id_category is None and range_min is not None and
              range_max is not None):

            cache_key = f"filter_console_range_{size}_{page}_{id_console}_{range_min}_{range_max}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product_inventory = GameDetail.objects.filter(
                precio__gte=range_min,
                precio__lt=range_max
            ).values('producto')
            product = Products.objects.filter(consola=id_console,
                                              pk__in=product_inventory).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif (id_console is None and id_category is not None and range_min is not None and
              range_max is not None):

            cache_key = f"filter_category_range_{size}_{page}_{id_category}_{range_min}_{range_max}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product_inventory = GameDetail.objects.filter(
                precio__gte=range_min,
                precio__lt=range_max
            ).values('producto')
            product = Products.objects.filter(tipo_juego=id_category,
                                              pk__in=product_inventory).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, 1 if count_rows == 0 else count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        elif (id_console is None and id_category is None and range_min is not None and
              range_max is not None):

            cache_key = f"filter_range_{size}_{page}_{range_min}_{range_max}"
            cached_data = cache.get(cache_key)
            if cached_data:
                return JsonResponse(cached_data)

            product_inventory = GameDetail.objects.filter(
                precio__gte=range_min,
                precio__lt=range_max
            ).values('producto')
            product = Products.objects.filter(pk__in=product_inventory).order_by("pk")
            count_rows = product.count()
            if size == "all":
                paginator = Paginator(product, count_rows)
            else:
                paginator = Paginator(product, size)
            try:
                response = paginator.page(page)
            except PageNotAnInteger:
                response = paginator.page(1)
            except EmptyPage:
                response = paginator.page(paginator.num_pages)
            serializer = ProductSerializer(response, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'total_items': count_rows,
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_products_by_type_game(request, id_type_game):
    if request.method == "GET":
        cache_key = "products_by_type_game"
        cached_data = cache.get(cache_key)
        if cached_data:
            return JsonResponse(cached_data)

        product = Products.objects.filter(tipo_juego=id_type_game,)
        if product.exists():
            serializer = ProductSerializer(product, many=True)
            payload = {'message': 'proceso exitoso',
                       'data': serializer.data,
                       'code': '00',
                       'status': 200}
            cache.set(cache_key, payload, timeout=259200)
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_products_by_range_price(request):
    if request.method == "GET":
        range_min = request.GET['range_min']
        range_max = request.GET['range_max']
        inventory_products = GameDetail.objects.filter(precio__gt=range_min, precio__lte=range_max, stock__gt=0)
        pk_list = inventory_products.values_list('producto', flat=True)
        product = Products.objects.filter(pk__in=pk_list)
        if product.exists():
            serializer = ProductSerializer(product, many=True)
            payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def price_suscription_product(request, id_product, type_account):
    if request.method == "GET":
        id_type_account_req = TypeSuscriptionAccounts.objects.filter(pk=type_account).first()
        #console_name = get_name_console_suscription(type_account)

        license_name = get_name_licencia_suscription(type_account)
        stock_for_product = GameDetail.objects.filter(
            producto=id_product,
            #consola__in=console_name,
            licencia__in=license_name,
            stock__gt=0
        )

        if not stock_for_product.exists():
            payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        if ("cuenta" in id_type_account_req.__str__().lower()
            or "pc" in id_type_account_req.__str__().lower()
            or "consola" in id_type_account_req.__str__().lower()):
            type_account_sale = 1
        else:
            type_account_sale = 2


        product_accounts = ProductAccounts.objects.filter(producto=id_product,
                                                          tipo_cuenta=type_account_sale,
                                                          activa=True)
        duration_account = get_duration_account(product_accounts)

        product = PriceForSuscription.objects.filter(producto=id_product,
                                                     estado=True,
                                                     duracion_dias_alquiler__in=duration_account,
                                                     tipo_producto__in=[type_account],
                                                     stock__gt = 0,
                                                     ).distinct('tiempo_alquiler')

        # else:
        #    product = PriceForSuscription.objects.filter(producto=id_product,
        #                                                 estado=True,
        #                                                 duracion_dias_alquiler__in=duration_account
        #                                                 ).distinct('tiempo_alquiler')

        if product.exists():
            serializer = SerializerPriceSuscriptionProduct(product, many=True)
            payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_licences(request):
    if request.method == "GET":
        cache_key = "licences"
        cached_data = cache.get(cache_key)
        if cached_data:
            return JsonResponse(cached_data)

        all_licenses = Licenses.objects.all()
        serializer = SerializerForTypes(all_licenses, many=True)
        payload = {'message': 'proceso exitoso',
                   'data': serializer.data,
                   'code': '00',
                   'status': 200}
        cache.set(cache_key, payload)
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_consoles(request):
    if request.method == "GET":
        cache_key = "consoles"
        cached_data = cache.get(cache_key)
        if cached_data:
            return JsonResponse(cached_data)
        all_consoles = Consoles.objects.all()
        serializer = SerializerForConsole(all_consoles, many=True)
        payload = {'message': 'proceso exitoso',
                   'data': serializer.data,
                   'code': '00',
                   'status': 200}
        cache.set(cache_key, payload, timeout=259200)
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_type_games(request):
    if request.method == "GET":
        all_type_games = TypeGames.objects.all()
        serializer = SerializerForTypes(all_type_games, many=True)
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_combination_price_by_game(request, id_product):
    if request.method == "GET":
        product_type = Products.objects.filter(pk=id_product).first().type_id.id_product_type
        combination = GameDetail.objects.filter(producto=id_product, stock__gt=0, precio__gt=0)

        if combination.exists():
            serializer = SerializerGameDetail(combination, many=True)
            payload = {'message': 'proceso exitoso', 'product_id': id_product,
                       "product_type": product_type, 'data': serializer.data,
                       'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'proceso exitoso', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def licence_by_product(request, id_product, id_console):
    if request.method == "GET":
        combination = GameDetail.objects.filter(producto=id_product,
                                                consola=id_console,
                                                #licencia__in=type_account_list,
                                                stock__gt=0).order_by('producto', 'consola', 'licencia',
                                                                      'stock').distinct()
        serializer = SerializerLicencesName(combination, many=True)
        payload = {'message': 'proceso exitoso', 'product_id': id_product, 'data': serializer.data,
                   'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


@csrf_exempt
def shopping_car(request, self=None):
    if request.method == "POST":
        body = GetJsonFromRequest.__int__(self, request)
        user_id = body['user_id']
        combination_id = body['id_combination']
        state = body['state']
        user = User.objects.filter(pk=user_id)
        product = GameDetail.objects.filter(pk=combination_id)
        if product.count() > 0 and user.count() > 0:
            shopping_car = ShoppingCar(
                usuario=user.get(),
                producto=product.get(),
                estado=state
            )
            shopping_car.save()
            payload = {'message': 'proceso exitoso', 'data': True, 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente o usuario no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def get_shopping_car(request):
    if request.method == "GET":
        user_id = request.GET['user_id']
        user = ShoppingCar.objects.filter(usuario=user_id, producto__stock__gt=0)
        state = True if request.GET['state'] == "true" else False
        if user.exists():
            if state:
                shopping_cars = ShoppingCar.objects.filter(usuario=user_id, estado=state,
                                                           producto__stock__gt=0).order_by('pk')
            else:
                shopping_cars = ShoppingCar.objects.filter(usuario=user_id, producto__stock__gt=0).order_by('pk')
            print(shopping_cars)
            shopping_cars_serialized = ShoppingCarSerializer(shopping_cars, many=True)
            payload = {'message': 'proceso exitoso', 'user_id': int(user_id),
                       'data': shopping_cars_serialized.data, 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente o usuario no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def sales_by_user(request, id_user):
    if request.method == "GET":
        token_user_id, is_superuser = _get_verified_jwt_user(request)
        if token_user_id is None:
            return JsonResponse({'message': 'no autenticado', 'code': '01', 'status': 401}, status=401)
        if not is_superuser and token_user_id != id_user:
            return JsonResponse({'message': 'no autorizado', 'code': '01', 'status': 403}, status=403)

        sales_by_user = (SaleDetail.objects.filter(usuario=id_user,
                                                   fecha_vencimiento__gt=now()
                                                   ).order_by('-pk') |
                         SaleDetail.objects.filter(usuario=id_user,
                                                   fecha_vencimiento=None
                                                   ).order_by('-pk'))
        # prefetch_related evita un query por fila para saber si tiene plan
        # de cuotas (ver SerializerSales.plan_id/plan_retirado).
        sales_by_user = sales_by_user.prefetch_related('payment_plan')
        serializer = SerializerSales(sales_by_user, many=True)
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def days_for_rentail(request):
    if request.method == "GET":
        days_rentail = DaysForRentail.objects.all()
        serializer = SerializerDaysForRentail(days_rentail, many=True)
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def type_accounts(request):
    if request.method == "GET":
        type_account_available = PriceForSuscription.objects.filter(stock__gt=0).values_list('tipo_producto', flat=True)
        type_account = TypeSuscriptionAccounts.objects.filter(pk__in=type_account_available)
        serializer = SerializerForTypes(type_account, many=True)
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def system_variables(request, variable):
    if request.method == "GET":
        system_variables = VariablesSistema.objects.filter(nombre_variable=variable, estado=True)
        serializer = SerializerForVariables(system_variables, many=True)
        if not serializer.data:
            return JsonResponse({'message': 'variable no encontrada', 'code': '01', 'status': 404}, status=404)
        payload = {'message': 'proceso exitoso', 'data': serializer.data[0], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


FESTIVE_THEME_VARIABLE = 'tema_festivo'
FESTIVE_THEMES = ('halloween', 'navidad', 'gta6', 'blackfriday', 'metroid')


def festive_theme(request):
    """Tema festivo activo del sitio (switch en el admin: Variables de sistema).
    Siempre responde 200 con {"theme": "none"|"halloween"|...} para que los
    frontends nunca fallen si la variable no existe o esta desactivada."""
    var = VariablesSistema.objects.filter(nombre_variable=FESTIVE_THEME_VARIABLE, estado=True).first()
    theme = (var.valor or '').strip().lower() if var else 'none'
    if theme not in FESTIVE_THEMES:
        theme = 'none'
    response = JsonResponse({'theme': theme})
    response['Cache-Control'] = 'public, max-age=60'
    return response


def system_variables_group(request, variable):
    if request.method == "GET":
        system_variables = VariablesSistema.objects.filter(nombre_variable__icontains=variable, estado=True)
        serializer = SerializerForVariables(system_variables, many=True)
        payload = {'message': 'proceso exitoso', 'data': serializer.data, 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


@csrf_exempt
def confirm_sale(request_data, transaction=None):
    """`transaction` es opcional (compatibilidad con el flujo viejo de
    ePayco, que llama confirm_sale con el body crudo sin tener un objeto
    Transactions a mano) -- Bold, Sistecrédito y transferencia sí lo pasan,
    porque cuotas/reserva necesitan enlazar el plan a la transacción de
    origen (transaction_origen_id) y avisarle a ventas (ver
    docs/cuotas-y-reserva.md §4.3 y §7)."""
    try:
        json_request = json.loads(request_data)
        id_user = json_request['id_user']
        coupon_code = json_request.get('couponCode')
        user = User.objects.filter(pk=id_user).first()
        message_html = ""
        cuotas_plan_html = ""
        reserva_planes = []
        ventas_items = []
        hubo_no_contado = False

        items_calculados_por_combo = {
            ic.get('id_combination'): ic for ic in (json_request.get('items_calculados') or [])
        }

        for item in json_request['data']:

            combination_selected:GameDetail = GameDetail.objects.filter(pk=item['id_combination']).first()

            if not combination_selected:
                global_exception_handler(request_data, None)
                return False

            modo_pago = (item.get('modo_pago') or 'contado').strip().lower()
            calculo_item = items_calculados_por_combo.get(item['id_combination']) or {}
            descuento_item = calculo_item.get('descuento') or 0
            product_selected = combination_selected.producto

            # Un producto sobre pedido no tiene cuenta cargada: se compra
            # cuando el cliente paga. Si aun asi llega como contado -- carrito
            # viejo, ficha cacheada, alguien llamando la API a mano -- el
            # camino de entrega inmediata leeria una cuenta que no existe y
            # mandaria el correo con usuario y contrasena en blanco, habiendo
            # cobrado igual. Se trata como reserva, que es lo que realmente es:
            # el mismo dinero (el anticipo es el precio completo) y el pedido
            # queda esperando en Planes de pago.
            if (modo_pago == 'contado' and combination_selected.reserva_activa
                    and combination_selected.cuenta_id is None
                    and getattr(product_selected, 'sobre_pedido', False)):
                modo_pago = 'reserva'

            if modo_pago == 'reserva':
                # Reserva: no se entrega nada, no se toca stock ni se crea
                # SaleDetail -- solo se congela el precio y se crea el plan.
                hubo_no_contado = True
                plan = planes.crear_plan_reserva(combination_selected, user, descuento_item, transaction)
                reserva_planes.append(plan)
                ventas_items.append(planes.item_ventas_plan_inicial(plan, plan.total_pagado))
                delete_shopping_product(item['id_combination'], id_user)
                continue

            # contado y cuotas se entregan igual, de inmediato.
            name_console: str = combination_selected.consola.descripcion
            account_selected = combination_selected.cuenta
            item['days_rentail'] = combination_selected.duracion_dias_alquiler

            if user and not user.is_superuser:
                combination_selected.stock = F('stock') - 1
                update_points_sale(
                    id_user,
                    product_selected.puntos_venta,
                    reference_type='product',
                    reference_id=product_selected.id_product,
                    description=f'Compra: {product_selected.title}',
                )
                delete_shopping_product(item['id_combination'], id_user)
                combination_selected.save()
            sale_detail = create_sale(item, id_user, account_selected)
            message_html += build_div_html(product_selected, combination_selected, account_selected, name_console)

            if modo_pago == 'cuotas':
                hubo_no_contado = True
                plan = planes.crear_plan_cuotas(combination_selected, user, descuento_item, transaction, sale_detail)
                cuotas_plan_html += emails_planes.bloque_plan_cuotas_creado(plan)
                ventas_items.append(planes.item_ventas_plan_inicial(plan, plan.total_pagado))
            else:
                ventas_items.append(planes.item_ventas_contado(
                    combination_selected, calculo_item.get('pago_hoy', 0) - descuento_item
                ))

        order_id = ','.join(str(item['id_combination']) for item in json_request['data'])
        apply_coupon_points(coupon_code, id_user, order_id)
        deduct_balance_exchange(id_user, json_request.get('balanceApplied') or 0)
        # Referidos: 1% de lo cobrado al dueño del código (mejor esfuerzo, nunca rompe la venta).
        referrals.credit_for_transaction(json_request.get('referralCode'), id_user, transaction)

        if message_html or cuotas_plan_html:
            try:
                alianzas_html = alianzas.bloque_correo()
            except Exception:
                alianzas_html = ""  # el aviso de aliados nunca debe romper la venta
            send_email_notification(id_user, message_html + cuotas_plan_html + alianzas_html)
        for plan in reserva_planes:
            emails_planes.enviar_correo_reserva_confirmada(user, plan)

        if hubo_no_contado:
            planes.notificar_ventas_planes(transaction, ventas_items)

        alegra.registrar_venta(transaction, ventas_items, json_request.get('facturacion'))

        return True
    except Exception as e:
        send_email = True
        global_exception_handler(request_data, e, send_email)
        return False

@csrf_exempt
def update_shopping_car(request, shooping_car_id, self=None):
    if request.method == "PUT":
        body = GetJsonFromRequest.__int__(self, request)
        state = body['state']
        shooping_car = ShoppingCar.objects.filter(pk=shooping_car_id)
        if shooping_car.count() > 0:
            ShoppingCar.objects.filter(pk=shooping_car_id).update(
                estado=state
            )
            payload = {'message': 'proceso exitoso', 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente o usuario no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


@csrf_exempt
def update_points_by_user(request, user_id, self=None):
    if request.method == "PUT":
        body = GetJsonFromRequest.__int__(self, request)
        points = body['points']
        user_selected = User.objects.filter(pk=user_id)
        if user_selected.count() > 0:
            User_Customized.objects.filter(user=user_id).update(
                puntos=points
            )
            payload = {'message': 'proceso exitoso', 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente o usuario no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


@csrf_exempt
def delete_product_shopping_car(request, shooping_car_id):
    if request.method == "DELETE":
        shooping_car = ShoppingCar.objects.filter(pk=shooping_car_id)
        if shooping_car.count() > 0:
            ShoppingCar.objects.filter(pk=shooping_car_id).delete()
            payload = {'message': 'proceso exitoso', 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")
        payload = {'message': 'producto no existente', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")


def sendEmail(request):
    # check_products_expired()
    send_email_notification(2, "<html><head>prueba</head><body>prueba</body></html>")
    return HttpResponse(JsonResponse({'message': "prueba email", "status": 200, "code": "00"}),
                        content_type="application/json")


@csrf_exempt
def manageFile(request):
    #ManegePricesFile()
    confirm_sale(request.body)
    return HttpResponse(JsonResponse({'message': 'File procesado', "status": 200, "code": "00"}),
                        content_type="application/json")


def create_sale(sale, id_user, account_selected):
    user = User.objects.filter(pk=id_user).first()
    combination = GameDetail.objects.filter(pk=sale['id_combination']).first()
    today = date.today()
    date_expiration = None
    # 0 dias de alquiler = sin vencimiento (antes quedaba vencida el mismo dia y
    # SaleDetail desaparecia de 'Compras', que filtra fecha_vencimiento > now()).
    if sale['is_rentail'] and int(sale['days_rentail'] or 0) > 0:
        date_expiration = today + timedelta(days=int(sale['days_rentail']))
    sale_detail = SaleDetail(
        usuario=user,
        producto=combination.producto,
        cuenta=account_selected,
        fecha_vencimiento=date_expiration,
        combinacion=combination
    )
    sale_detail.save()
    return sale_detail


def update_points_sale(id_user, points, reference_type=None, reference_id=None, description=''):
    """Credit points for a completed sale and record it in the ledger.

    Kept as a bulk .update() (not a fetched instance .save()) to preserve the
    original no-op-if-no-profile behavior; the ledger row is written from a
    fresh read right after, so balance_after always reflects what actually
    landed in the DB.
    """
    if not points:
        return
    instance_user = User.objects.filter(pk=id_user).first()
    if not instance_user:
        return
    updated = User_Customized.objects.filter(user=instance_user).update(
        puntos=F("puntos") + points
    )
    if not updated:
        return
    profile = User_Customized.objects.filter(user=instance_user).first()
    PointTransaction.objects.create(
        user=instance_user,
        delta=points,
        balance_after=profile.puntos,
        reason='PURCHASE',
        reference_type=reference_type,
        reference_id=str(reference_id) if reference_id is not None else None,
        description=description,
        created_at=now(),
    )


def apply_coupon_points(coupon_code, id_user, order_id):
    """If couponCode is present, credit its points_given and log the redemption.

    NOTA: la búsqueda del cupón ya NO filtra por is_valid=True. El descuento
    del cupón se aplicó en el checkout cuando el cupón SI era válido; si aquí
    exigimos que siga siendo válido, cualquier cupón que expire o se
    desactive despues de la compra pierde su registro de uso para siempre,
    aunque la venta sí haya ocurrido con el cupón aplicado. is_valid solo
    debe controlar si un cupón puede seguir usándose en compras nuevas, no si
    una compra ya hecha queda registrada.
    """
    if not coupon_code:
        return
    # La busqueda es insensible a mayusculas por la misma razon que arriba no
    # se filtra por is_valid: el checkout valida con name_coupon__iexact (ver
    # _calculate_cart_amount), asi que un cliente que escriba "juegapc" en vez
    # de "JUEGAPC" completa la compra con el cupon aplicado. Si aqui exigimos
    # el mismo caso exacto, esa compra no deja CouponRedemption: el canje no
    # cuenta contra los limites de uso y el pedido desaparece de la cola de
    # entrega, en silencio y sin error visible.
    coupon = Coupon.objects.filter(name_coupon__iexact=coupon_code).first()
    if not coupon:
        return
    instance_user = User.objects.filter(pk=id_user).first()
    if not instance_user:
        return
    if coupon.points_given:
        updated = User_Customized.objects.filter(user=instance_user).update(
            puntos=F("puntos") + coupon.points_given
        )
        if updated:
            profile = User_Customized.objects.filter(user=instance_user).first()
            PointTransaction.objects.create(
                user=instance_user,
                delta=coupon.points_given,
                balance_after=profile.puntos,
                reason='COUPON',
                reference_type='coupon',
                reference_id=str(coupon.id_coupon),
                description=f'Cupón {coupon.name_coupon} (orden {order_id})',
                created_at=now(),
            )
    CouponRedemption.objects.create(
        coupon=coupon,
        user=instance_user,
        order_id=order_id,
    )
    # Cupón de premio de la ruleta (MANUAL_CLAIM): usarlo en una compra aprobada
    # desbloquea el premio. Solo pasa de LOCKED a UNLOCKED; es idempotente.
    PrizeClaim.objects.filter(coupon=coupon, user=instance_user, status='LOCKED').update(
        status='UNLOCKED', order_id=order_id, unlocked_at=now()
    )


def deduct_balance_exchange(id_user, amount):
    """Descuenta el saldo (balance_exchange) aplicado como descuento en la compra.

    balance_exchange vive en users_user_customized pero solo el modelo
    SQLAlchemy de FastAPI lo declara (ver app/models.py, UserCustomized); el
    modelo Django (User_Customized) no tiene ese campo. Se usa SQL directo en
    vez de añadirlo al ORM para no arrastrar una migración de un campo que ya
    existe en la tabla real. GREATEST(...,0) evita saldo negativo si hay una
    carrera con otro canje concurrente.
    """
    if not amount or amount <= 0:
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE users_user_customized SET balance_exchange = GREATEST(balance_exchange - %s, 0) "
            "WHERE user_id = %s",
            [amount, id_user],
        )


def delete_shopping_product(id_combination: str, id_user: str):
    product_shoping_car = ShoppingCar.objects.filter(usuario=id_user, producto__exact=id_combination)
    if product_shoping_car.exists():
        product_shoping_car.delete()


def search_combination(id_product, type_account, days_rentail):
    #solo aplica para productos de suscripcion
    type_account_suscription = get_name_console_suscription(type_account)
    licence_name = get_name_licencia_suscription(type_account)
    combination = GameDetail.objects.filter(producto=id_product,
                                            consola=type_account_suscription,
                                            duracion_dias_alquiler = days_rentail,
                                            licencia__in=licence_name,
                                            stock__gt=0)
    if combination.exists():
        return combination.first().id_game_detail
    return 0


def send_email_notification(user_id, message_html):
    email_to = User.objects.filter(pk=user_id).first().email
    soup = BeautifulSoup(settings.EMAIL_FOR_SALE, features="html.parser")
    extra_soup = BeautifulSoup(message_html, 'html.parser')
    body = soup.find(id="body") or soup
    body.append(extra_soup)
    SendEmail().__int__(str(soup), settings.SUBJECT_EMAIL_FOR_SALE, email_to)


def build_div_html(product, combination, account_selected, name_console):
    string_pass = account_selected.password
    if string_pass is None:
        string_pass = ""
    # type_id_id=3 = suscripcion general (Crunchyroll, HBO Max, Flujo TV, etc.):
    # la consola real de la combinacion sigue siendo una consola fisica (ej.
    # xbox) a proposito, para que el sistema de precios/admin la reconozca
    # (ver commit a370c51 en hardcoregames-front, mismo criterio del badge
    # "Multi" del catalogo). Aqui replicamos ese override solo visual.
    if getattr(product, 'type_id_id', None) == 3:
        name_console = "Multiplataforma"
    return f'''<div style="margin-bottom: 20%;">
               <h3>{product.title}</h3>
               <div style="margin-bottom: auto;">
                  <div style="float:right;font-weight:600;font-size:16px;">
                     <img src="{product.image}" width="30" class="CToWUd" data-bit="iit">
                  </div>
                  <li style="margin-bottom: 10px;">
                     <lu>
                        <b>Usuario:</b><br> {account_selected.cuenta}
                     </lu>
                  </li>
                  <li>
                     <lu>
                        <b>Contraseña:</b> {string_pass}
                     </lu>
                  </li> 
                  <li>
                     <lu>
                        <b>Licencia:</b> {combination.licencia}
                     </lu>
                  </li>
                  <li>
                     <lu>
                        <b>Consola:</b> {name_console if name_console is not None else str(combination.consola).capitalize()}
                     </lu>
                  </li>
               </div>
            </div>
            <hr style="border-color:#e0e0e0;border-width:1px">'''


def check_products_expired():
    products_expired = SaleDetail.objects.filter(fecha_vencimiento__lt=date.today())
    for product in products_expired:
        SaleDetail.objects.filter(pk=product.id_sale_detail).update(fecha_vencimiento=None)
        Products.objects.filter(pk=product.producto.id_product).update(stock=F('stock') + 1)
        GameDetail.objects.filter(pk=product.combinacion.id_game_detail).update(stock=F('stock') + 1)

        account = ProductAccounts.objects.filter(pk=product.cuenta.id_product_accounts)
        if not account.first().activa:
            account.update(activa=True)


def get_duration_account(product_account):
    durations = []
    for i in product_account:
        exist_game_detail = GameDetail.objects.filter(producto_id=i.producto.id_product, duracion_dias_alquiler=i.dias_duracion).exists()
        if exist_game_detail and durations.count(i.dias_duracion) == 0:
            durations += [i.dias_duracion]
    return durations


def get_type_account_suscription(type_account):
    type_account_suscription = TypeSuscriptionAccounts.objects.filter(pk=type_account).values().first()
    if ("cuenta" in type_account_suscription.get("descripcion").lower() or
        "consola" in type_account_suscription.get("descripcion").lower() or
        "pc" in type_account_suscription.get("descripcion").lower()):
        type_account_result = 1
    else:
        type_account_result = 2

    return type_account_result


def get_name_console_suscription(type_account):
    #buscar el tipo de consola que se va a comprar de acuerdo al tipo de cuenta de suscripcion
    return Consoles.objects.filter(descripcion__contains="xbox").first()


def get_name_licencia_suscription(type_account):
    type_account_suscription = TypeSuscriptionAccounts.objects.filter(pk=type_account).values().first()
    if ("consola" in type_account_suscription.get("descripcion").lower()):
        return [Licenses.objects.filter(descripcion="Primaria").values().first().get("id_license"),
                Licenses.objects.filter(descripcion="Secundaria").values().first().get("id_license")]
    if ("pc" in type_account_suscription.get("descripcion").lower()):
        return [Licenses.objects.filter(descripcion__icontains="pc").values().first().get("id_license")]
    return [Licenses.objects.filter(descripcion__contains="digo").values().first().get("id_license")]

def confirm_sale_get(request):
    if request.method == "GET":
        token = request.GET.get('token')
        if validate_token(token):
            console_id = convert_console_name(request.GET.get('console').rstrip().lower())
            product_selected = Products.objects.filter(pk=request.GET.get('id_product').rstrip())
            license = Licenses.objects.filter(pk=request.GET.get('id_licencia').strip())
            account = ProductAccounts.objects.filter(cuenta__iexact=request.GET.get('account').rstrip())
            console = Consoles.objects.filter(pk=console_id)
            days_retail = request.GET.get('days_rentail').rstrip() if request.GET.get('days_rentail').rstrip() != 'null' else 0
            combination_selected = GameDetail.objects.filter(producto=product_selected.first(),
                                                             consola=console.first(),
                                                             licencia=license.first(),
                                                             duracion_dias_alquiler = days_retail,
                                                             stock__gt=0
                                                             ).first()
            sale = {}
            if not combination_selected or not product_selected.exists() :
                payload = {'message': 'producto no existente',
                           'code': '00',
                           'status': 200}
                return HttpResponse(JsonResponse(payload), content_type="application/json")

            if not account.exists():
                payload = {'message': 'cuenta no existente',
                           'code': '00',
                           'status': 200}
                return HttpResponse(JsonResponse(payload), content_type="application/json")

            combination_selected.stock = F('stock') - 1
            sale['id_combination'] = combination_selected.id_game_detail
            combination_selected.save()

            check_account_stock(combination_selected, account)
            sale['is_rentail'] = request.GET.get('is_rentail')
            sale['days_rentail'] = days_retail
            create_sale(sale, 1, account.first())
            payload = {'message': 'se ha actualizado el stock satisfactoriamente!!!', 'data': [], 'code': '00', 'status': 200}
            return HttpResponse(JsonResponse(payload), content_type="application/json")

        payload = {'message': 'token invalido', 'data': [], 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")
def validate_token(token):
    expected = settings.TOKEN_CONFIRM_SALE
    if not expected or not token:
        return False
    return __import__('hmac').compare_digest(token.encode(), expected.encode())

def convert_console_name(console_name):
    console_name = console_name.replace(" ", "").lower()
    if console_name == "ps4":
        return 1
    elif console_name == "ps5":
        return 2
    elif console_name == "xbox":
        return 5
    else:
        return 6

def convert_name_type_suscription_account(type_name):
    type_name = type_name.replace(" ", "").lower()
    if type_name == "xbox":
        return 3
    if type_name == "codigo":
        return 2
    if type_name == "pc":
        return 1

def check_account_stock(product_selected, account):
    count_stock = GameDetail.objects.filter(pk=product_selected.pk,
                                            stock__gt=1).count()
    if count_stock < 1:
        account.update(activa=False)

def update_stock(product_selected):
    sum_stocks = GameDetail.objects.filter(producto=product_selected.first().pk,
                                           stock__gt=0).aggregate(Sum('stock'))
    product_selected.update(stock=sum_stocks['stock__sum'])


@csrf_exempt
def request_api_epayco(request):
    ref_payco = request.GET.get('ref_payco') if request.GET.get('ref_payco') is not None \
        else get_transaction_saved(request)
    x_ref_epayco = request.GET.get('x_ref_payco')
    if ref_payco is not None or x_ref_epayco is not None:
        if ref_payco is not None:
            adapter = AdapterEpaycoApi()
            response = adapter.request_get(ref_payco)
            success_value = response.get('success')
            is_accepted = (response.get('data', {}).get('x_transaction_state') or "").lower() == "aceptada"
            confirm_sale_body = response.get('data').get('x_extra7')
            is_pending = (response.get('data', {}).get('x_transaction_state') or "").lower() == "pendiente"
            if is_pending:
                response["data"]["x_id_invoice"] = request.GET.get("x_id_factura", "x_id_invoice")
                save_transaction(response, ref_payco)
                return redirect(settings.PENDING_URL)
        else:
            success_value = (request.GET.get("x_response") or "").lower() == "aceptada"
            is_accepted = (request.GET.get('x_transaction_state') or "").lower() == "aceptada"
            confirm_sale_body = request.GET.get('x_extra7')
            ref_payco = x_ref_epayco if ref_payco is None else ref_payco
            response = {
                "data": {
                    "x_amount": request.GET.get('x_amount'),
                    "x_bank_name": request.GET.get('x_bank_name'),
                    "ref_payco": ref_payco,
                    "x_id_invoice": request.GET.get('x_id_invoice'),
                    "x_extra6": request.GET.get('x_extra6'),
                    "x_extra7": request.GET.get('x_extra7'),
                    "x_transaction_state": request.GET.get('x_transaction_state') or ""
                }
            }
        exist_transaction = save_transaction(response, ref_payco)

        if not exist_transaction:
            return redirect(settings.CONFIRMATION_URL)

        if success_value is not None and is_accepted:
            if confirm_sale(confirm_sale_body):
                return redirect(settings.CONFIRMATION_URL)
            else:
                return redirect(settings.DECLINED_URL)

    return redirect(settings.DECLINED_URL)

def check_for_disable_account(product):
    if (GameDetail.objects.filter(cuenta=product.first().cuenta, stock__gt=0)
            .count() == 0):
        return True

    return False
    
def global_exception_handler(request_data, exception, send_email=False):
    if send_email:
        try:
            body_data = json.loads(request_data)
        except (TypeError, json.JSONDecodeError):
            body_data = request_data
        message_html = f"<html><head>Ha ocurrido un error en una compra </head><body>{exception} con el request: <br> {body_data}</body></html>"
        SendEmail().__int__(message_html, "Ha ocurrido un error", settings.FROM_EMAIL)

def save_transaction(response, ref_payco):
    id_invoice = response.get('data').get('x_id_invoice')
    status = response.get('data', {}).get('x_transaction_state', "").lower()


    if Transactions.objects.filter(id_invoice=id_invoice).exists():
        Transactions.objects.filter(ref_payco=ref_payco).update(ref_payco=ref_payco,
                                                                status=status)
        return False

    extra7_param = response.get("data", {}).get("x_extra7")
    if extra7_param:
        try:
            extra7_data = json.loads(extra7_param)
        except json.JSONDecodeError:
            extra7_data = {}
    else:
        extra7_data = {}
    id_user = extra7_data.get('id_user', None)

    try:
        Transactions(
            status=status,
            amount=response.get('data', {}).get('x_amount') or 0,
            payment_id=(response.get('data', {}).get('x_bank_name') or "").lower(),
            ref_payco=ref_payco,
            id_invoice=id_invoice,
            user_id=User.objects.filter(pk=id_user).first(),
        ).save()
    except Exception as e:
        print(f"An error occurred while saving the transaction: {e}")

    return True

def get_transaction_saved(request):
    id_invoice = request.GET.get('x_id_invoice')
    transaction = Transactions.objects.filter(id_invoice=id_invoice).first()
    if transaction is not None:
        return transaction.ref_payco
    return None

def clear_cache(request):
    if request.method == "GET":
        cache.clear()
        payload = {'message': 'cache cleared', 'code': '00', 'status': 200}
        return HttpResponse(JsonResponse(payload), content_type="application/json")

def confirm_sale_bold(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    order_id = request.GET.get('bold-order-id')
    status = request.GET.get('bold-tx-status')

    if not all([order_id, status]):
        return JsonResponse({"error": "Missing required fields"}, status=400)

    transaction = Transactions.objects.filter(ref_payco=order_id).first()
    if not transaction:
        return JsonResponse({"error": "Transaction not found"}, status=404)

    # Este endpoint es el retorno del navegador: el query string lo controla
    # quien tenga el link, sin firma. NUNCA confirmar la venta ni entregar
    # llaves a partir de "status" aquí — eso es responsabilidad exclusiva de
    # bold_webhook/process_bold_event, que sí verifica HMAC. Aquí solo se
    # decide a qué pantalla mandar al navegador, leyendo el estado real que
    # ya haya escrito el webhook.
    real_status = transaction.status
    if real_status in ("approved", "SALE_APPROVED"):
        return redirect(settings.CONFIRMATION_URL)
    if real_status in ("failed", "SALE_REJECTED", "rejected"):
        return redirect(settings.DECLINED_URL)

    pending_url = getattr(settings, 'PENDING_URL', None) or settings.CONFIRMATION_URL
    return redirect(pending_url)


@csrf_exempt
def bold_webhook(request):
    logger.info("Received a request at bold_webhook")

    if request.method != "POST":
        logger.warning("Invalid request method: %s", request.method)
        return JsonResponse({"error": "Method not allowed"}, status=405)

    # Leer signature y body ANTES de responder: el socket de la request se
    # cierra apenas la vista retorna, asi que si el hilo de abajo intenta
    # leer request.body despues de eso, revienta con
    # "OSError: Bad file descriptor" (UnreadablePostError) y el evento se
    # pierde en silencio -- Bold ya recibio 200 y no reintenta.
    signature = request.headers.get("x-bold-signature", "")
    body = request.body

    response = JsonResponse({"message": "Event received successfully"}, status=200)

    def process_request():
        logger.error("Request body: %s", body)
        logger.error("Received signature: %s", signature)

        str_message = body.decode(encoding="utf-8")
        encoded = base64.b64encode(str_message.encode("utf-8"))

        secret_key = settings.SECRET_KEY_BOLD.encode()
        hashed = hmac.new(key=secret_key, digestmod=hashlib.sha256, msg=encoded).hexdigest()

        logger.error(f"Signature: {signature.encode()}")
        logger.error(f"Hashed: {hashed.encode()}")

        is_valid_request = hmac.compare_digest(hashed.encode(), signature.encode())

        if not is_valid_request:
            logger.error("Signature validation failed")
            return

        logger.info("Signature validation succeeded")

        try:
            data = json.loads(body)
            logger.info("Parsed request data: %s", data)
            process_bold_event(data)
        except json.JSONDecodeError as e:
            logger.error("Failed to parse JSON: %s", e)
        except Exception as e:
            logger.exception("Error processing event: %s", e)

        logger.info("bold_webhook processing completed")

    threading.Thread(target=process_request).start()

    return response

def process_bold_event(data):
    event_type = data.get("type")
    franchise = (data.get("data", {}).get("card", {}).get("franchise") or
                data.get("data", {}).get("payment_method", {}))
    transaction_id = data.get("data", {}).get("metadata", {}).get("reference")

    transaction = Transactions.objects.filter(ref_payco=transaction_id).first()

    if not transaction:
        logger.warning("bold event para una referencia desconocida: %s", transaction_id)
        return

    if (transaction.status not in ("approved", "SALE_APPROVED") and
        event_type == "SALE_APPROVED"):

        logger.info("Processing SALE_APPROVED event for transaction: %s", transaction_id)
        transaction.status = event_type
        transaction.payment_id = franchise
        transaction.save()

        # Cuotas y reserva (ver docs/cuotas-y-reserva.md §4.4): si esta
        # transacción es el pago de una cuota siguiente (no un checkout
        # nuevo), confirmarla como tal en vez de confirm_sale.
        if cambios.transaction_es_cambio(transaction):
            cambios.confirm_change_payment(transaction)
        elif planes.transaction_es_cuota(transaction):
            planes.confirm_installment_payment(transaction)
        else:
            confirm_sale(transaction.request, transaction=transaction)

    elif transaction.status == "approved":
        logger.info("Transaction already approved: %s", transaction_id)
        transaction.payment_id = franchise
        transaction.save()

    elif event_type == "SALE_REJECTED":
        logger.info("Processing SALE_REJECTED event for transaction: %s", transaction_id)
        transaction.status = event_type
        transaction.save()

MEMBERSHIP_DISCOUNT_PERCENT = {
    'LOW': 1,
    'MID': 2,
    'HIGH': 5,
}


def _get_membership_discount_percent(user_id):
    """Porcentaje de descuento VIP del miembro de YouTube, o (None, 0) si no
    tiene una membresía activa. `status` solo lo cambia el sync diario (ver
    app/jobs/sync_youtube_members.py en el repo fastapi) -- nunca se confía
    en nada declarado por el cliente."""
    link = YoutubeMembershipLink.objects.filter(user_id=user_id, status='ACTIVE').first()
    if not link or not link.tier:
        return None, 0
    return link.tier, MEMBERSHIP_DISCOUNT_PERCENT.get(link.tier, 0)


def _calculate_cart_amount(parsed_transaction, allow_plans=True):
    """Recalcula el total del carrito desde el catálogo real (precio, cupón,
    saldo, descuento VIP de miembro) -- nunca se toma de lo que declare el
    cliente. Usada tanto por Bold como por Sistecrédito para que el mismo
    bug de precio no pueda arreglarse en un lado y seguir abierto en el otro.

    Cada ítem trae opcionalmente `modo_pago` ('contado' por defecto, para no
    romper clientes viejos que no lo mandan). `allow_plans=False` (usado por
    Sistecrédito) rechaza el carrito si algún ítem no es de contado -- ver
    docs/cuotas-y-reserva.md §4.3.

    Devuelve (user_id, calculated_amount, cart_items, error_response,
    membership_discount, items_calculados). Si algo no cuadra,
    error_response es un JsonResponse listo para devolver y los demás
    valores son None. `membership_discount` es None si no se aplicó, o
    {'tier': ..., 'percent': ..., 'amount_saved': ...} si sí.
    `items_calculados` es la lista `{id_combination, modo_pago, pago_hoy,
    descuento}` que los flujos que crean Transactions guardan dentro del
    JSON de `request` (ver §4.3).
    """
    user_id = parsed_transaction.get('id_user')
    cart_data = parsed_transaction.get('data') or []
    if not user_id or not cart_data:
        return None, None, None, JsonResponse({"error": "Carrito vacío o usuario inválido"}, status=400), None, None

    combination_ids = [item.get('id_combination') for item in cart_data]
    if not all(combination_ids):
        return None, None, None, JsonResponse({"error": "Combinación de producto inválida en el carrito"}, status=400), None, None

    # Una misma variante no puede aparecer dos veces con modos distintos.
    modos_por_combo = {}
    for item in cart_data:
        combo_id = item.get('id_combination')
        modo = (item.get('modo_pago') or 'contado').strip().lower()
        if combo_id in modos_por_combo and modos_por_combo[combo_id] != modo:
            return None, None, None, JsonResponse(
                {"error": "Un mismo producto no puede tener dos modos de pago distintos en el carrito"}, status=400
            ), None, None
        modos_por_combo[combo_id] = modo

    game_details = {
        gd.id_game_detail: gd
        for gd in GameDetail.objects.filter(pk__in=combination_ids).select_related('producto', 'licencia', 'consola')
    }
    if len(game_details) != len(set(combination_ids)):
        return None, None, None, JsonResponse({"error": "Uno o más productos ya no existen"}, status=400), None, None

    if not allow_plans and any(m != 'contado' for m in modos_por_combo.values()):
        return None, None, None, JsonResponse(
            {"error": "Sistecrédito no disponible para cuotas o reserva"}, status=400
        ), None, None

    today = date.today()
    cart_items = []
    calculated_subtotal = 0
    any_item_on_week_offer = False
    for combo_id in combination_ids:
        gd = game_details[combo_id]
        modo_pago = modos_por_combo[combo_id]
        has_offer_price = 0 < gd.precio_descuento < gd.precio
        precio_contado = gd.precio_descuento if has_offer_price else gd.precio

        if modo_pago == 'cuotas':
            if not gd.cuotas_activas or gd.licencia_id not in (1, 2) or gd.stock <= 0:
                return None, None, None, JsonResponse(
                    {"error": f"El producto {combo_id} no admite pago por cuotas"}, status=400
                ), None, None
            pago_hoy = gd.cuota_inicial if gd.cuota_inicial else gd.valor_cuota
        elif modo_pago == 'reserva':
            fecha_lanzamiento = gd.producto.fecha_lanzamiento if gd.producto else None
            # Los productos "sobre pedido" (p. ej. el ancla de la landing /zelda)
            # se reservan aunque su fecha de lanzamiento ya llegó o pasó: el
            # lanzamiento no los cierra, solo `reserva_activa` decide.
            sobre_pedido = bool(gd.producto and gd.producto.sobre_pedido)
            fecha_ok = sobre_pedido or (fecha_lanzamiento and fecha_lanzamiento > today)
            if not gd.reserva_activa or not fecha_ok:
                return None, None, None, JsonResponse(
                    {"error": f"El producto {combo_id} no admite reserva"}, status=400
                ), None, None
            pago_hoy = gd.monto_reserva
        else:
            modo_pago = 'contado'
            pago_hoy = precio_contado
            if has_offer_price:
                any_item_on_week_offer = True

        calculated_subtotal += pago_hoy
        cart_items.append({
            'id_combination': combo_id,
            'quantity': 1,
            'category_id': gd.producto_id,
            'licencia_id': gd.licencia_id,
            'duracion_dias_alquiler': gd.duracion_dias_alquiler,
            'modo_pago': modo_pago,
            'pago_hoy': pago_hoy,
        })

    pago_hoy_por_combo = {i['id_combination']: i['pago_hoy'] for i in cart_items}
    calculated_amount = calculated_subtotal
    coupon_discount = 0

    coupon_code = parsed_transaction.get('couponCode')
    if coupon_code:
        user = User.objects.filter(pk=user_id).first()
        coupon = Coupon.objects.filter(name_coupon__iexact=coupon_code).first()
        if not user or not coupon:
            return None, None, None, JsonResponse({"error": "Cupón inválido"}, status=400), None, None

        is_valid, reason = coupon.validate_coupon(user, calculated_subtotal, cart_items)
        if not is_valid:
            return None, None, None, JsonResponse({"error": f"Cupón inválido: {reason}"}, status=400), None, None

        # Reservas/preventas: solo admiten cupón de referido o de preventa.
        if any(i['modo_pago'] == 'reserva' for i in cart_items) and coupon.source not in ('REFERRAL', 'PREVENTA'):
            return None, None, None, JsonResponse(
                {"error": "Cupón inválido: las reservas solo admiten cupones de referido o de preventa."}, status=400
            ), None, None

        def _unit_price(combo_id):
            # El cupón se evalúa sobre el pago de hoy de cada ítem (inicial
            # de cuotas / monto de reserva / precio de contado), no sobre el
            # total del plan -- ver docs/cuotas-y-reserva.md §4.3.
            return pago_hoy_por_combo[combo_id]

        eligible_items = [i for i in cart_items if coupon.item_matches(i)]

        # When the coupon restricts which gift licencia (Primaria/Secundaria)
        # an anchor's licencia unlocks, a gift item only stays eligible if
        # the cart also has an anchor item (one of requires_product's
        # product_ids) whose licencia unlocks it. The unlock map defaults to
        # strict identity (compra Primaria -> regala Primaria only; compra
        # Secundaria -> regala Secundaria only) unless the rule's `value`
        # gives an explicit `unlocks` map — e.g. PROMO2X1 sets Primaria to
        # unlock both Primaria and Secundaria (a Primaria buyer may also take
        # the cheaper Secundaria gift), while Secundaria still unlocks only
        # Secundaria, so a cheap anchor can never reach an expensive gift.
        # Multiple anchors in the same cart union their unlocked licencias.
        license_rule = coupon.rules.filter(rule_type='matching_license_to_anchor').first()
        if license_rule is not None:
            anchor_product_ids = set()
            for rule in coupon.rules.filter(rule_type='requires_product'):
                anchor_product_ids |= set((rule.value or {}).get('product_ids', []))
            anchor_licenses = {
                game_details[i['id_combination']].licencia_id
                for i in cart_items
                if game_details[i['id_combination']].producto_id in anchor_product_ids
            }
            unlocks_map = (license_rule.value or {}).get('unlocks') or {}
            unlocked_gift_licenses = set()
            for lic in anchor_licenses:
                allowed = unlocks_map.get(str(lic))
                unlocked_gift_licenses |= set(allowed) if allowed is not None else {lic}
            eligible_items = [
                i for i in eligible_items
                if game_details[i['id_combination']].licencia_id in unlocked_gift_licenses
            ]

        # A coupon can cap how many matching cart items actually receive the
        # discount (e.g. "buy game A, get ONE of these other games free" —
        # not every matching game the customer happens to add). Without
        # this, a coupon restricted to several products discounts every one
        # of them if the customer adds them all — "buy 1 get unlimited"
        # instead of "buy 1 get 1". When capped, the cheapest matching items
        # are discounted first so the customer keeps the best deal while
        # margin on the rest is protected.
        max_discounted_items = None
        for rule in coupon.rules.filter(rule_type='max_discounted_items'):
            limit = (rule.value or {}).get('limit')
            if limit is not None:
                max_discounted_items = int(limit) if max_discounted_items is None else min(max_discounted_items, int(limit))

        if max_discounted_items is not None and len(eligible_items) > max_discounted_items:
            eligible_items = sorted(eligible_items, key=lambda i: _unit_price(i['id_combination']))[:max_discounted_items]

        eligible_total = sum(_unit_price(i['id_combination']) for i in eligible_items)

        discount = 0
        if coupon.discount_type == 'FIXED_AMOUNT' and coupon.fixed_amount > 0:
            discount = min(coupon.fixed_amount, eligible_total)
        elif coupon.percentage_off and coupon.percentage_off > 0:
            discount = round(eligible_total * coupon.percentage_off / 100)

        calculated_amount = max(calculated_subtotal - discount, 0)
        coupon_discount = discount

    try:
        balance_applied = int(parsed_transaction.get('balanceApplied') or 0)
    except (TypeError, ValueError):
        balance_applied = 0

    if balance_applied < 0:
        return None, None, None, JsonResponse({"error": "balanceApplied inválido"}, status=400), None, None

    # Descuento VIP de miembro de YouTube: excluyente con cupón, saldo y
    # oferta de semana (el margen real por variante es delgado en los
    # productos que más rotan, un descuento acumulado los deja sin margen).
    # Se calcula ANTES de restar el saldo para que ambos actúen sobre la
    # misma base, pero nunca los dos a la vez: si ya hubo cupón o hay saldo
    # por aplicar, no se ofrece.
    membership_discount = None
    if coupon_discount == 0 and balance_applied == 0 and not any_item_on_week_offer:
        tier, percent = _get_membership_discount_percent(user_id)
        if percent > 0:
            amount_saved = round(calculated_amount * percent / 100)
            calculated_amount = max(calculated_amount - amount_saved, 0)
            membership_discount = {'tier': tier, 'percent': percent, 'amount_saved': amount_saved}

    if balance_applied > 0:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT balance_exchange FROM users_user_customized WHERE user_id = %s",
                [user_id],
            )
            row = cursor.fetchone()
        current_balance = row[0] if row else 0
        if balance_applied > current_balance:
            return None, None, None, JsonResponse({"error": "Saldo insuficiente"}, status=400), None, None
        calculated_amount = max(calculated_amount - balance_applied, 0)

    # Reparto del descuento total (cupón + saldo + VIP) entre los ítems,
    # proporcional a su pago de hoy, redondeando y cargando el residuo al
    # último ítem -- ver docs/cuotas-y-reserva.md §3.2.
    total_discount = max(calculated_subtotal - calculated_amount, 0)
    items_calculados = []
    if cart_items:
        acumulado = 0
        for idx, i in enumerate(cart_items):
            if idx == len(cart_items) - 1:
                descuento_item = total_discount - acumulado
            elif calculated_subtotal > 0:
                descuento_item = round(total_discount * i['pago_hoy'] / calculated_subtotal)
            else:
                descuento_item = 0
            acumulado += descuento_item
            items_calculados.append({
                'id_combination': i['id_combination'],
                'modo_pago': i['modo_pago'],
                'pago_hoy': i['pago_hoy'],
                'descuento': descuento_item,
            })

    return user_id, calculated_amount, cart_items, None, membership_discount, items_calculados


# Tarifa de servicio para tarjeta/PSE vía Bold: replica exacta de
# CARD_FEE_PERCENT/CARD_FEE_FIXED en frontend-v2/src/components/CheckoutPage.tsx
# (bold.co/tarifas, feb 2026: ~2.99%+$900 COP + 19% IVA). El frontend la suma
# al total para mostrarla y para lo que le pide a Bold que cobre, pero nunca se
# confía en el monto que declara el cliente (misma regla que el resto de este
# archivo) -- aquí se recalcula server-side y solo se acepta el total del
# catálogo o ese mismo total + esta tarifa exacta, nada más. Sin esto,
# generate_hash_bold rechazaba TODO pago con tarjeta con "El monto no coincide
# con el carrito" en cuanto el frontend empezó a sumar la tarifa (bug real,
# 12/09/2026).
CARD_FEE_PERCENT = 0.0356
CARD_FEE_FIXED = 1100


def _compute_card_fee(net_amount):
    return round(net_amount * CARD_FEE_PERCENT) + CARD_FEE_FIXED


@csrf_exempt
def generate_hash_bold(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = parse_request_data(request)
    if not data:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    amount = data.get('amount')
    currency = data.get('currency')
    request_transaction = data.get('request_transaction')

    if not all([amount, currency, request_transaction]):
        return JsonResponse({"error": "Missing required fields"}, status=400)

    try:
        parsed_transaction = json.loads(request_transaction)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "request_transaction inválido"}, status=400)

    user_id, calculated_amount, cart_items, error_response, membership_discount, items_calculados = \
        _calculate_cart_amount(parsed_transaction)
    if error_response:
        return error_response

    try:
        received_amount = int(amount)
    except (TypeError, ValueError):
        return JsonResponse({"error": "amount inválido"}, status=400)

    amount_with_card_fee = calculated_amount + _compute_card_fee(calculated_amount)
    if received_amount == calculated_amount:
        final_amount = calculated_amount
    elif received_amount == amount_with_card_fee:
        final_amount = amount_with_card_fee
    else:
        logger.warning(
            "generate_hash_bold: monto no coincide (recibido=%s calculado=%s con_tarifa=%s user_id=%s)",
            received_amount, calculated_amount, amount_with_card_fee, user_id,
        )
        return JsonResponse({"error": "El monto no coincide con el carrito"}, status=400)

    order_id = generate_order_id()
    signature = generate_signature(order_id, final_amount, currency, settings.SECRET_KEY_BOLD)

    transaction = create_transaction_record(order_id, final_amount, request_transaction, items_calculados)
    _log_membership_discount(transaction, user_id, membership_discount)

    payload = build_payload(order_id, signature)
    return JsonResponse(payload, status=200)


def _log_membership_discount(transaction, user_id, membership_discount):
    """Auditoria del descuento VIP realmente aplicado en un checkout, para
    poder medir su impacto en margen (ver
    [[ventas-hc-modelo-de-costeo-y-abonos]]). No-op si no aplicó."""
    if not membership_discount:
        return
    MembershipDiscountLog.objects.create(
        transaction=transaction,
        user_id=user_id,
        tier=membership_discount['tier'],
        percent_applied=membership_discount['percent'],
        amount_saved=membership_discount['amount_saved'],
        applied_at=now(),
    )

def parse_request_data(request):
    try:
        return json.loads(request.body)
    except json.JSONDecodeError:
        return None

def generate_signature(order_id, amount, currency, secret_key):
    linked_string = f"{order_id}{amount}{currency}{secret_key}"
    m = hashlib.sha256()
    m.update(linked_string.encode())
    return m.hexdigest()

def _facturacion_guardable(parsed_transaction):
    """{'facturacion': {...}} validado, o {} si el comprador no pidió factura
    electrónica o los datos no son válidos (ver alegra.normalizar_facturacion)."""
    facturacion = alegra.normalizar_facturacion(parsed_transaction.get("facturacion"))
    return {"facturacion": facturacion} if facturacion else {}


def create_transaction_record(order_id, amount, request_transaction, items_calculados=None):
    parsed = json.loads(request_transaction)
    user_id = parsed["id_user"]
    facturacion = alegra.normalizar_facturacion(parsed.get("facturacion"))
    parsed.pop("facturacion", None)
    if facturacion:
        parsed["facturacion"] = facturacion
    request_transaction = json.dumps(parsed)
    if items_calculados is not None:
        # items_calculados viaja dentro del mismo JSON que confirm_sale ya
        # sabe leer -- ver docs/cuotas-y-reserva.md §4.3.
        parsed["items_calculados"] = items_calculados
        request_transaction = json.dumps(parsed)
    return Transactions.objects.create(
        status="pendiente",
        amount=amount,
        payment_id="bold",
        ref_payco=order_id,
        id_invoice=order_id,
        request=request_transaction,
        user_id=User.objects.filter(pk=user_id).first()
    )

def build_payload(order_id, signature):
    return {
        'apiKey': settings.API_KEY_BOLD,
        'integritySignature': signature,
        'orderId': order_id,
        'redirectionUrl': settings.REDIRECTION_URL_BOLD,
        'code': '00',
        'status': 200
    }

def get_lower_price(pk,):
    lower_price = GameDetail.objects.filter(
        producto=pk,
        stock__gt=0,
    ).aggregate(Min('precio'))
    return lower_price['precio__min']


def generate_order_id():
    now = datetime.datetime.now()
    timestamp = int(now.timestamp() * 1000)
    order_id = f"inv_{timestamp}_{secrets.token_hex(8)}"

    return order_id

def get_lowest_price_by_product(product_id):
    lowest_price = (GameDetail.objects.filter(producto_id=product_id, stock__gt=0, precio__gt=0)
                    .aggregate(Min('precio')))
    return lowest_price['precio__min'] or 0


# ---------------------------------------------------------------------------
# Sistecrédito ("CrediNet" pasarela de créditos) -- ver memoria
# sistecredito-api-contrato-tecnico para el contrato completo. A diferencia
# de Bold, esta pasarela no firma sus notificaciones: la única manera de
# confiar en una notificación es re-consultar GetTransactionResponse y
# comparar, tal como indica su propia guía de integración.
# ---------------------------------------------------------------------------

SISTECREDITO_BASE_URL = "https://api.credinet.co/pay"
SISTECREDITO_PAYMENT_METHOD_ID = 2
SISTECREDITO_SURCHARGE_MULTIPLIER = 1.20
SISTECREDITO_TERMINAL_STATUSES = {"Rejected", "Cancelled", "Expired", "Abandoned", "Failed"}


def _sistecredito_headers():
    return {
        "Content-Type": "application/json",
        "SCLocation": "0,0",
        "SCOrigen": "Production",
        "country": "co",
        "Ocp-Apim-Subscription-Key": os.getenv("SISTECREDITO_SUBSCRIPTION_KEY", ""),
        "ApplicationKey": os.getenv("SISTECREDITO_STORE_ID", ""),
        "ApplicationToken": os.getenv("SISTECREDITO_VENDOR_ID", ""),
    }


@csrf_exempt
def sistecredito_create(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = parse_request_data(request)
    if not data:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    request_transaction = data.get('request_transaction')
    # El documento ya no se le pide al comprador: Sistecrédito lo identifica en
    # su propia página (paymentRedirectUrl apunta a su login). Mandárselo aquí
    # lo obliga a validar el crédito de inmediato y devuelve 709 si ese
    # documento no está registrado -- se rompía antes de poder redirigir.
    # Se sigue aceptando el campo por compatibilidad con el widget anterior.
    doc_type = (data.get('docType') or '').strip().upper()

    if not request_transaction:
        return JsonResponse({"error": "Faltan datos del carrito"}, status=400)

    try:
        parsed_transaction = json.loads(request_transaction)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "request_transaction inválido"}, status=400)

    # allow_plans=False: Sistecrédito queda deshabilitado si hay algún ítem
    # que no sea contado (ver docs/cuotas-y-reserva.md §4.3).
    user_id, calculated_amount, cart_items, error_response, membership_discount, items_calculados = \
        _calculate_cart_amount(parsed_transaction, allow_plans=False)
    if error_response:
        return error_response

    # Recargo exclusivo de este medio de pago. Se aplica aquí, sobre el
    # monto ya recalculado del catálogo -- nunca se toca el precio mostrado
    # en el resto de la tienda ni en otros métodos de pago.
    sistecredito_amount = round(calculated_amount * SISTECREDITO_SURCHARGE_MULTIPLIER)

    # is_rentail no se le pide al cliente -- se deriva aquí de
    # duracion_dias_alquiler (no hay otro campo "tipo" en GameDetail). El
    # widget del checkout arma el carrito leyendo /shopping-car/, cuya
    # respuesta no trae ese dato; pedírselo al cliente fue justo el bug que
    # rompió confirm_sale durante las pruebas (KeyError 'is_rentail').
    rentail_by_combo = {
        gd.id_game_detail: bool(gd.duracion_dias_alquiler)
        for gd in GameDetail.objects.filter(pk__in=[i['id_combination'] for i in cart_items])
    }
    stored_request = json.dumps({
        'id_user': user_id,
        'data': [
            {'id_combination': item['id_combination'], 'is_rentail': rentail_by_combo[item['id_combination']]}
            for item in cart_items
        ],
        'couponCode': parsed_transaction.get('couponCode'),
        'referralCode': parsed_transaction.get('referralCode'),
        'balanceApplied': parsed_transaction.get('balanceApplied'),
        'items_calculados': items_calculados,
        **_facturacion_guardable(parsed_transaction),
    })

    # Sistecrédito solo acepta alfanuméricos y guiones en invoice. Un "_" (o
    # un ".") hace que /pay/create devuelva 709 con el código original vacío,
    # un error que no dice nada y que costó una tarde de diagnóstico el
    # 21/08/2026. generate_order_id() usa "_", que Bold sí acepta.
    order_id = generate_order_id().replace("_", "-")

    transaction = Transactions.objects.create(
        status="pendiente",
        amount=sistecredito_amount,
        payment_id="sistecredito",
        ref_payco="",
        id_invoice=order_id,
        request=stored_request,
        user_id=User.objects.filter(pk=user_id).first(),
    )
    _log_membership_discount(transaction, user_id, membership_discount)

    sandbox_active = os.getenv("SISTECREDITO_SANDBOX", "false").strip().lower() == "true"

    body = {
        "invoice": order_id,
        "description": "Compra Hardcore Games",
        # userType: 0 persona natural, 1 juridica (G-ALI-08). La guia lo
        # escribe capitalizado pero la API real exige minusculas: mandar
        # "PaymentMethodId" devuelve 606 PaymentMethodCannotBeEmpty.
        "paymentMethod": {
            "paymentMethodId": SISTECREDITO_PAYMENT_METHOD_ID,
            "userType": 1 if doc_type == "NIT" else 0,
        },
        "currency": "COP",
        "value": sistecredito_amount,
        "sandbox": {"isActive": sandbox_active, "status": "Approved"},
        "urlResponse": os.getenv("SISTECREDITO_URL_RESPONSE", "https://www.hardcoregames.co/purchases"),
        "urlConfirmation": os.getenv(
            "SISTECREDITO_URL_CONFIRMATION",
            "https://admin.hardcoregames.co/products/sistecreditoWebhook/",
        ),
        "methodConfirmation": "POST",
    }

    try:
        response = requests.post(
            f"{SISTECREDITO_BASE_URL}/create",
            json=body,
            headers=_sistecredito_headers(),
            timeout=15,
        )
        response_data = response.json()
    except (requests.RequestException, ValueError):
        logger.exception("sistecredito_create: fallo al conectar con Sistecrédito")
        transaction.status = "failed"
        transaction.save()
        return JsonResponse({"error": "No se pudo conectar con Sistecrédito"}, status=502)

    # /pay/create responde HTTP 201 en éxito (no 200 pese a lo que sugieren
    # las capturas de la guía, que son de otro endpoint) -- la señal real de
    # éxito/error es el campo errorCode del body, igual que documentan sus
    # propios ejemplos de error (errorCode 400/738/etc va dentro del JSON).
    if not response.ok or response_data.get("errorCode", 0) != 0:
        logger.warning("sistecredito_create: pasarela rechazó la creación: %s", response_data)
        transaction.status = "failed"
        transaction.save()
        return JsonResponse(
            {"error": response_data.get("message", "Sistecrédito rechazó la transacción")}, status=400
        )

    sistecredito_id = response_data.get("data", {}).get("_id")
    if not sistecredito_id:
        transaction.status = "failed"
        transaction.save()
        return JsonResponse({"error": "Respuesta inesperada de Sistecrédito"}, status=502)

    transaction.ref_payco = sistecredito_id
    transaction.save()

    payment_redirect_url = _sistecredito_poll_redirect_url(sistecredito_id)
    if not payment_redirect_url:
        # No es un error: Sistecrédito puede tardar un poco más en entregar
        # la URL. El frontend debe reintentar la consulta contra
        # confirmSaleSistecredito o volver a golpear este endpoint con el
        # transactionId ya conocido -- por ahora solo se expone el id.
        return JsonResponse({
            "transactionId": sistecredito_id,
            "paymentRedirectUrl": None,
            "amount": sistecredito_amount,
            "message": "Sistecrédito está procesando el intento, reintenta en unos segundos",
        }, status=202)

    # amount va en la respuesta para que el widget pueda contrastar el total
    # que le mostró al cliente contra el que de verdad se va a cobrar, y
    # avisar en vez de redirigir a una cifra distinta de la que vio.
    return JsonResponse({
        "transactionId": sistecredito_id,
        "paymentRedirectUrl": payment_redirect_url,
        "amount": sistecredito_amount,
    }, status=200)


def _sistecredito_poll_redirect_url(sistecredito_id, attempts=6, delay_seconds=1.5):
    """GetTransactionResponse no entrega paymentRedirectUrl en el primer
    intento -- hay que hacer polling corto, tal como indica la guía oficial
    de Sistecrédito. Devuelve la URL, o None si llegó a un estado terminal
    de fallo o se agotaron los intentos.
    """
    for _ in range(attempts):
        try:
            response = requests.get(
                f"{SISTECREDITO_BASE_URL}/GetTransactionResponse",
                params={"transactionId": sistecredito_id},
                headers=_sistecredito_headers(),
                timeout=10,
            )
            response_data = response.json()
        except (requests.RequestException, ValueError):
            logger.exception("sistecredito poll: fallo consultando GetTransactionResponse")
            return None

        payment_response = response_data.get("data", {}).get("paymentMethodResponse", {}) or {}
        redirect_url = payment_response.get("paymentRedirectUrl")
        status_response = payment_response.get("statusResponse")

        if redirect_url:
            return redirect_url
        if status_response in SISTECREDITO_TERMINAL_STATUSES:
            return None

        time.sleep(delay_seconds)

    return None


def confirm_sale_sistecredito(request):
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    sistecredito_id = request.GET.get('paymentRef')
    if not sistecredito_id:
        return JsonResponse({"error": "Missing required fields"}, status=400)

    transaction = Transactions.objects.filter(ref_payco=sistecredito_id, payment_id="sistecredito").first()
    if not transaction:
        return JsonResponse({"error": "Transaction not found"}, status=404)

    # Igual que confirm_sale_bold: este es el retorno del navegador, sin
    # firma. Solo lee el estado que ya haya escrito sistecredito_webhook
    # tras re-verificar -- nunca aprueba nada desde aquí.
    if transaction.status == "approved":
        return redirect(settings.CONFIRMATION_URL)
    if transaction.status == "failed":
        return redirect(settings.DECLINED_URL)

    pending_url = getattr(settings, 'PENDING_URL', None) or settings.CONFIRMATION_URL
    return redirect(pending_url)


@csrf_exempt
def sistecredito_webhook(request):
    logger.info("Received a request at sistecredito_webhook")

    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    # Igual que bold_webhook: leer el body ANTES de responder, porque el
    # socket se cierra apenas la vista retorna y el hilo de abajo reventaría
    # con "Bad file descriptor" si intentara leerlo después.
    body = request.body

    response = JsonResponse({"message": "Event received successfully"}, status=200)

    def process_request():
        try:
            notified_data = json.loads(body)
        except json.JSONDecodeError:
            logger.error("sistecredito_webhook: body no es JSON válido")
            return

        sistecredito_id = notified_data.get("_id")
        if not sistecredito_id:
            logger.warning("sistecredito_webhook: notificación sin _id")
            return

        # Sistecrédito no firma sus notificaciones. Su propia guía recomienda
        # re-consultar directamente con ellos y comparar antes de confiar en
        # el body recibido -- nunca se aprueba una venta solo porque llegó un
        # POST con el shape correcto.
        try:
            verify_response = requests.get(
                f"{SISTECREDITO_BASE_URL}/GetTransactionResponse",
                params={"transactionId": sistecredito_id},
                headers=_sistecredito_headers(),
                timeout=10,
            )
            verified_data = verify_response.json().get("data", {}) or {}
        except (requests.RequestException, ValueError):
            logger.exception("sistecredito_webhook: fallo verificando con GetTransactionResponse")
            return

        if verified_data.get("_id") != sistecredito_id:
            logger.error("sistecredito_webhook: la verificación no coincide para %s", sistecredito_id)
            return

        process_sistecredito_event(verified_data)

    threading.Thread(target=process_request).start()

    return response


def process_sistecredito_event(verified_data):
    sistecredito_id = verified_data.get("_id")
    transaction_status = verified_data.get("transactionStatus")

    transaction = Transactions.objects.filter(ref_payco=sistecredito_id, payment_id="sistecredito").first()

    if not transaction:
        # /pay/create puede fallar DESPUES de que la pasarela ya creo la
        # transaccion de su lado (error 709 visto en produccion el 21/08):
        # en ese caso nunca llegamos a guardar el _id y la notificacion
        # llegaria huerfana. El invoice si viaja en el body que enviamos, asi
        # que sirve de segundo enlace. Sin esto, una transaccion aprobada en
        # esas condiciones se pierde en silencio y el cliente paga sin
        # recibir nada -- el reflejo exacto de la fuga del sandbox.
        invoice = verified_data.get("invoice")
        if invoice:
            transaction = Transactions.objects.filter(
                id_invoice=invoice, payment_id="sistecredito"
            ).first()
        if transaction and sistecredito_id:
            transaction.ref_payco = sistecredito_id
            transaction.save()
            logger.warning(
                "sistecredito: notificacion enlazada por invoice %s (el _id %s no estaba guardado)",
                invoice, sistecredito_id,
            )

    if not transaction:
        logger.warning("sistecredito event para una referencia desconocida: %s", sistecredito_id)
        return

    if transaction.status == "approved":
        logger.info("sistecredito: transacción ya estaba aprobada: %s", sistecredito_id)
        return

    if transaction_status == "Approved":
        transaction.status = "approved"
        transaction.save()
        confirm_sale(transaction.request, transaction=transaction)
    elif transaction_status in SISTECREDITO_TERMINAL_STATUSES:
        transaction.status = "failed"
        transaction.save()


# ---------------------------------------------------------------------------
# Transferencia Bre-B (Nequi/Davivienda) -- confirmación automática vía
# pagos-nequi. Mismo patrón de "hash de aprobación" que Bold/Sistecrédito:
# se crea la transacción en 'pendiente' y solo un webhook verificado la
# mueve a 'approved' y llama a confirm_sale().
# ---------------------------------------------------------------------------

TRANSFERENCIA_PAYMENT_ID = "transferencia_brebb"
PAGOS_NEQUI_BASE_URL = os.getenv("PAGOS_NEQUI_BASE_URL", "").rstrip("/")
PAGOS_NEQUI_API_KEY = os.getenv("PAGOS_NEQUI_API_KEY", "")
TRANSFERENCIA_WEBHOOK_SECRET = os.getenv("TRANSFERENCIA_WEBHOOK_SECRET", "")
# Fallback si todavía no existe la fila en VariablesSistema (primer deploy).
TRANSFERENCIA_BREB_KEY_DEFAULT = os.getenv("TRANSFERENCIA_BREB_KEY", "@nequimil688")
TRANSFERENCIA_BREB_KEY_VARIABLE = "transferencia_breb_key"

# Reserva de Zelda (frontend-v2 /zelda, GameDetail id_game_detail=6565):
# cobra a una llave Bre-B propia, distinta de la del resto de la tienda --
# pedido explicito del negocio (23/09/2026), el verificador de pagos ya
# quedo enlazado a esta llave. No toca TRANSFERENCIA_BREB_KEY_VARIABLE ni el
# fallback de arriba: el resto de checkouts por transferencia sigue igual.
ZELDA_RESERVA_COMBINATION_ID = 6565
ZELDA_RESERVA_BREB_KEY = "@3016266045"


def _get_breb_key(cart_items=None):
    """La llave se edita desde el admin (Variables de sistema) para poder
    cambiar de cuenta bancaria sin tocar código ni redesplegar. Se lee en
    caliente en cada checkout -- no hay caché, es una sola fila. Excepcion:
    la reserva de Zelda usa su propia llave fija (ver ZELDA_RESERVA_BREB_KEY),
    nunca la de VariablesSistema."""
    if cart_items and any(item.get("id_combination") == ZELDA_RESERVA_COMBINATION_ID for item in cart_items):
        return ZELDA_RESERVA_BREB_KEY
    row = VariablesSistema.objects.filter(
        nombre_variable=TRANSFERENCIA_BREB_KEY_VARIABLE, estado=True
    ).first()
    return row.valor.strip() if row and row.valor else TRANSFERENCIA_BREB_KEY_DEFAULT


def _pagos_nequi_call(method, path, json_body, timeout=10):
    """POST/GET autenticado contra pagos-nequi (X-Api-Key, no cookie de
    sesion). Nunca lanza: devuelve None si la app de pagos no esta
    configurada o no respondio -- quien llama decide que hacer con eso."""
    if not PAGOS_NEQUI_BASE_URL or not PAGOS_NEQUI_API_KEY:
        logger.error("pagos-nequi no configurado (falta PAGOS_NEQUI_BASE_URL o PAGOS_NEQUI_API_KEY)")
        return None
    try:
        response = requests.request(
            method, f"{PAGOS_NEQUI_BASE_URL}{path}",
            json=json_body, headers={"X-Api-Key": PAGOS_NEQUI_API_KEY}, timeout=timeout,
        )
        if not response.ok:
            logger.error("pagos-nequi %s %s -> %s: %s", method, path, response.status_code, response.text[:300])
            return None
        return response.json()
    except requests.RequestException:
        logger.exception("Fallo llamando a pagos-nequi %s %s", method, path)
        return None


def _cancel_previous_pending_transferencias(user_id):
    """Si el mismo cliente ya tenía un checkout de transferencia sin resolver,
    lo cancela antes de crear el nuevo.

    Dos pedidos 'pendiente' con el mismo nombre de pagador y (normalmente) el
    mismo monto son indistinguibles para el matching automático de
    pagos-nequi: try_match_payment nunca aprueba sola un pago si hay más de
    un candidato con nombre compatible, así que un reintento de checkout
    dejaba las dos expectativas en baja confianza esperando revisión manual
    aunque el nombre calzara perfecto (caso real: pedido de Johan Figueroa,
    18/09/2026).

    Solo se cancela si pagos-nequi confirma que la expectativa seguía
    'activa' (nadie había transferido nada todavía). Si ya tiene un pago
    enganchado -- aunque sea de baja confianza -- se deja intacta: cancelarla
    ahí perdería la pista de una plata que ya entró, y esa la tiene que
    resolver un humano desde el panel, no un checkout nuevo del cliente.
    """
    pendientes = Transactions.objects.filter(
        user_id=user_id, payment_id=TRANSFERENCIA_PAYMENT_ID, status="pendiente",
    )
    for transaction in pendientes:
        result = _pagos_nequi_call("POST", f"/api/expectations/{transaction.ref_payco}/cancel", {})
        if result and result.get("cancelled"):
            transaction.status = "cancelada"
            transaction.save()
            logger.info(
                "transferencia: %s cancelada por reintento de checkout del mismo usuario",
                transaction.ref_payco,
            )
        else:
            logger.warning(
                "transferencia: no se pudo cancelar %s al reintentar checkout "
                "(ya tiene pago enganchado o pagos-nequi no respondió) -- se deja para revisión manual",
                transaction.ref_payco,
            )


@csrf_exempt
def transferencia_create(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = parse_request_data(request)
    if not data:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    nombre_pagador = (data.get("nombre_pagador") or "").strip()
    request_transaction = data.get("request_transaction")
    if not nombre_pagador or not request_transaction:
        return JsonResponse({"error": "Faltan datos del pedido o el nombre del pagador"}, status=400)

    try:
        parsed_transaction = json.loads(request_transaction)
    except (json.JSONDecodeError, TypeError):
        return JsonResponse({"error": "request_transaction invalido"}, status=400)

    user_id, calculated_amount, cart_items, error_response, membership_discount, items_calculados = \
        _calculate_cart_amount(parsed_transaction)
    if error_response:
        return error_response

    _cancel_previous_pending_transferencias(user_id)

    order_id = generate_order_id()
    # nombre_pagador viaja dentro del mismo JSON que confirm_sale() ya sabe
    # leer (solo usa id_user/data/couponCode/balanceApplied, el resto lo
    # ignora) -- asi no hace falta ninguna columna ni migracion nueva.
    # items_calculados igual (ver docs/cuotas-y-reserva.md §4.3).
    stored_request = json.dumps({
        **{k: val for k, val in parsed_transaction.items() if k != "facturacion"},
        "nombre_pagador": nombre_pagador, "items_calculados": items_calculados,
        **_facturacion_guardable(parsed_transaction),
    })

    transaction = Transactions.objects.create(
        status="pendiente",
        amount=calculated_amount,
        payment_id=TRANSFERENCIA_PAYMENT_ID,
        ref_payco=order_id,
        id_invoice=order_id,
        request=stored_request,
        user_id=User.objects.filter(pk=user_id).first(),
    )
    _log_membership_discount(transaction, user_id, membership_discount)

    registered = _pagos_nequi_call("POST", "/api/expectations", {
        "transaction_id": order_id,
        "nombre_pagador": nombre_pagador,
        "monto_cop": calculated_amount,
    })
    if registered is None:
        # Sin esto, el pedido queda pendiente para siempre -- nadie lo va a
        # confirmar nunca. Mejor fallar la creacion y que el cliente
        # reintente a que quede huerfano.
        transaction.status = "failed"
        transaction.save()
        return JsonResponse({"error": "No se pudo iniciar la verificacion del pago, intenta de nuevo"}, status=502)

    return JsonResponse({
        "transactionId": order_id,
        "amount": calculated_amount,
        "breBKey": _get_breb_key(cart_items),
        "deadlineAt": registered.get("deadline_at"),
    }, status=200)


@csrf_exempt
def transferencia_confirmar_envio(request):
    """El cliente dio clic en 'Ya transferi'. Requiere el mismo Bearer JWT
    que salesByUser -- solo el dueno del pedido (o un superusuario) puede
    correr su propio plazo. Si la transacción es el pago de una cuota
    (ver docs/cuotas-y-reserva.md §4.4), un `planToken` que coincida con el
    del plan autoriza igual, sin JWT -- para el enlace de invitado."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = parse_request_data(request)
    transaction_id = data.get("transactionId") if data else None
    if not transaction_id:
        return JsonResponse({"error": "Falta transactionId"}, status=400)

    transaction = Transactions.objects.filter(ref_payco=transaction_id, payment_id=TRANSFERENCIA_PAYMENT_ID).first()
    if not transaction:
        return JsonResponse({"error": "Transaction not found"}, status=404)

    if not (planes.autoriza_por_plan_token(transaction, data.get("planToken"))
            or cambios.autoriza_por_cambio_token(transaction, data.get("planToken"))):
        token_user_id, is_superuser = _get_verified_jwt_user(request)
        if token_user_id is None:
            return JsonResponse({"error": "No autenticado"}, status=401)
        if not is_superuser and transaction.user_id_id != token_user_id:
            return JsonResponse({"error": "No autorizado"}, status=403)

    result = _pagos_nequi_call("POST", f"/api/expectations/{transaction_id}/confirm-transfer", {})
    if result is None:
        return JsonResponse({"error": "No se pudo registrar la confirmacion, intenta de nuevo"}, status=502)

    return JsonResponse({"ok": True, "deadlineAt": result.get("deadline_at")}, status=200)


@csrf_exempt
def transferencia_status(request):
    """Polling desde el frontend mientras muestra el modal 'Verificando'.
    Mismo `planToken` opcional que transferencia_confirmar_envio."""
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    transaction_id = request.GET.get("transactionId")
    if not transaction_id:
        return JsonResponse({"error": "Falta transactionId"}, status=400)

    transaction = Transactions.objects.filter(ref_payco=transaction_id, payment_id=TRANSFERENCIA_PAYMENT_ID).first()
    if not transaction:
        return JsonResponse({"error": "Transaction not found"}, status=404)

    if not (planes.autoriza_por_plan_token(transaction, request.GET.get("planToken"))
            or cambios.autoriza_por_cambio_token(transaction, request.GET.get("planToken"))):
        token_user_id, is_superuser = _get_verified_jwt_user(request)
        if token_user_id is None:
            return JsonResponse({"error": "No autenticado"}, status=401)
        if not is_superuser and transaction.user_id_id != token_user_id:
            return JsonResponse({"error": "No autorizado"}, status=403)

    return JsonResponse({"status": transaction.status}, status=200)


def _notify_transferencia_cancelada(transaction):
    try:
        email_to = transaction.user_id.email
        html = (
            f"<p>Hola,</p>"
            f"<p>Tu pedido por transferencia (referencia {transaction.id_invoice}) "
            f"por ${transaction.amount:,.0f} COP fue cancelado porque no pudimos confirmar el pago "
            f"a tiempo.</p>"
            f"<p>Si ya hiciste la transferencia, respondenos por WhatsApp con tu comprobante "
            f"y lo resolvemos manualmente.</p>"
        )
        SendEmail().__int__(html, "Tu pedido por transferencia fue cancelado", email_to)
    except Exception:
        logger.exception("No se pudo enviar el correo de cancelacion para %s", transaction.id_invoice)


@csrf_exempt
def transferencia_webhook(request):
    """Llamado por pagos-nequi cuando resuelve una expectativa de pago
    (match automatico de alta confianza, vinculacion manual de un empleado,
    o vencimiento del plazo). Mismo esquema de firma que Bold, adaptado:
    HMAC-SHA256 sobre el body crudo, sin el paso de base64 intermedio que
    exige especificamente la pasarela de Bold."""
    logger.info("Received a request at transferencia_webhook")

    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    signature = request.headers.get("x-pagos-signature", "")
    body = request.body

    response = JsonResponse({"message": "Event received successfully"}, status=200)

    def process_request():
        if not TRANSFERENCIA_WEBHOOK_SECRET:
            logger.error("transferencia_webhook: TRANSFERENCIA_WEBHOOK_SECRET no configurado")
            return

        expected = hmac.new(TRANSFERENCIA_WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            logger.error("transferencia_webhook: firma invalida")
            return

        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            logger.error("transferencia_webhook: body no es JSON valido")
            return

        process_transferencia_event(data)

    threading.Thread(target=process_request).start()

    return response


VENTAS_WEBHOOK_URL = os.getenv("VENTAS_WEBHOOK_URL", "https://ventas.srv936408.hstgr.cloud/webhooks/bold/")
VENTAS_TRANSFERENCIA_PAYMENT_METHOD = "TRANSFERENCIA_BREB"


def _notify_ventas_module(transaction):
    """Registra la venta en el módulo interno de ventas
    (ventas.srv936408.hstgr.cloud), reusando el mismo webhook y el mismo shape
    de evento que ya usa el webhook real de Bold ahí -- así corren del lado de
    ventas la misma lógica de match de catálogo, comisión y descuento de
    stock. Mismo patrón que ya usa /root/hc-ventas/reconciliar_ventas.py para
    las ventas de Sistecrédito (que tampoco pasan por Bold).

    Nunca debe poder tumbar la aprobación real de la venta si falla: solo se
    loguea, igual que el resto de integraciones "best effort" de este módulo."""
    try:
        request_data = json.loads(transaction.request)
        combination_ids = [
            item["id_combination"] for item in request_data.get("data", [])
            if item.get("id_combination")
        ]
        combinations = GameDetail.objects.filter(pk__in=combination_ids).select_related(
            "producto", "licencia", "consola"
        )
        # GameDetail.__str__ ya arma "Título | Licencia | Consola | Días" --
        # el mismo formato que el voucher de Bold y que reconciliar_ventas.py
        # reconstruye a mano por SQL para Sistecrédito.
        descripcion = " + ".join(str(gd) for gd in combinations)
        payload = {
            "data": {
                "amount": {"total": int(transaction.amount)},
                "payer_email": transaction.user_id.email if transaction.user_id else "",
                "payment_method": VENTAS_TRANSFERENCIA_PAYMENT_METHOD,
                "metadata": {"reference": transaction.id_invoice, "description": descripcion},
            }
        }
        response = requests.post(VENTAS_WEBHOOK_URL, json=payload, timeout=15)
        if not response.ok:
            logger.error(
                "Registro en el módulo de ventas falló (status=%s) para %s: %s",
                response.status_code, transaction.id_invoice, response.text[:300],
            )
    except Exception:
        logger.exception(
            "No se pudo registrar en el módulo de ventas la transferencia %s", transaction.id_invoice
        )


def process_transferencia_event(data):
    # Preventas (transaction_id "PV-...") se resuelven en su propio modulo.
    from preventas import services as preventas_services
    if preventas_services.handle_event(data):
        return
    transaction_id = data.get("transaction_id")
    confidence = data.get("confidence")

    transaction = Transactions.objects.filter(
        ref_payco=transaction_id, payment_id=TRANSFERENCIA_PAYMENT_ID
    ).first()
    if not transaction:
        logger.warning("transferencia event para una referencia desconocida: %s", transaction_id)
        return

    if confidence == "alta":
        if transaction.status == "approved":
            logger.info("transferencia: transaccion ya estaba aprobada: %s", transaction_id)
            return
        logger.info("transferencia: aprobando %s (payment_id de pagos-nequi=%s)",
                    transaction_id, data.get("payment_id"))
        transaction.status = "approved"
        transaction.save()

        # Cuotas y reserva (ver docs/cuotas-y-reserva.md §4.4): si esta
        # transacción es el pago de una cuota siguiente, confirmarla como
        # tal. El aviso a ventas para carritos con planes lo hace
        # confirm_sale internamente (_notify_ventas_planes); el aviso "de
        # forma Bold" (_notify_ventas_module) solo aplica si TODO el
        # carrito era de contado -- si hay mezcla, el evento de planes ya
        # lleva también los ítems de contado (§4.3).
        if cambios.transaction_es_cambio(transaction):
            cambios.confirm_change_payment(transaction)
        elif planes.transaction_es_cuota(transaction):
            planes.confirm_installment_payment(transaction)
        else:
            confirm_sale(transaction.request, transaction=transaction)
            if not planes.transaction_tiene_planes(transaction):
                _notify_ventas_module(transaction)
    elif confidence == "vencida":
        # Solo cancela si sigue pendiente -- si ya se aprobo (por ejemplo un
        # match de alta confianza que llego justo antes que el barrido de
        # vencimiento), nunca se revierte una venta ya entregada.
        if transaction.status != "pendiente":
            logger.info(
                "transferencia: vencimiento ignorado, la transaccion ya no esta pendiente: %s (status=%s)",
                transaction_id, transaction.status,
            )
            return
        transaction.status = "cancelada"
        transaction.save()
        _notify_transferencia_cancelada(transaction)
    else:
        logger.warning("transferencia_webhook: confidence desconocida %r para %s", confidence, transaction_id)