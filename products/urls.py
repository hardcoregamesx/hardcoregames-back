from django.urls import path

from products import views, views_alianzas, views_cambios, views_planes

urlpatterns = [
    path("getAllProducts/", views.get_all_products, name="get_all_products"),
    path("getFavProducts/", views.get_favorite_products, name="get_favorite_products"),
    path("getFeaturedProducts/", views.get_featured_products, name="get_featured_products"),
    path("getNewsProducts/", views.get_news_for_products, name="get_news_for_products"),
    path("getProductById/<int:id_product>", views.get_products_by_id, name="get_products_by_id"),
    path("findProductByName/<str:name_product>", views.find_product_by_name, name="find_product_by_name"),
    path("getProductByTypeGame/<int:id_type_game>", views.get_products_by_type_game, name="get_products_by_type_game"),
    path("getProductByTypeConsole/<int:id_console>", views.get_products_by_type_console, name="get_products_by_id"),
    path("filterProduct/", views.filter_product, name="filter_product"),
    path("getProductByRangePrice/", views.get_products_by_range_price, name="get_products_by_range_price"),
    path("priceSuscriptionProduct/<int:id_product>/<int:type_account>", views.price_suscription_product, name="price_suscription_product"),
    path("getCombinationPriceByGame/<int:id_product>", views.get_combination_price_by_game, name="get_combination_price_by_game"),
    path("licenceByProduct/<int:id_product>/<int:id_console>", views.licence_by_product, name="licence_by_product"),
    path("daysForRentail/", views.days_for_rentail, name="daysForRentail"),
    path("salesByUser/<int:id_user>", views.sales_by_user, name="salesByUser"),
    path("getLicensces/", views.get_licences, name="get_products_by_id"),
    path("getConsoles/", views.get_consoles, name="get_products_by_id"),
    path("getTypeGames/", views.get_type_games, name="get_type_games"),
    path("getShoppingCar/", views.get_shopping_car, name="get_shopping_car"),
    path("confirmSaleGet/", views.confirm_sale_get, name="confirm_sale_get"),
    path("updateShoppingCar/<int:shooping_car_id>", views.update_shopping_car, name="update_shopping_car"),
    path("pointsByUser/<int:user_id>", views.update_points_by_user, name="update_points_by_user"),
    path("deleteShoppingCar/<int:shooping_car_id>", views.delete_product_shopping_car, name="delete_shopping_car"),
    path("shoppingCar/", views.shopping_car, name="shopping_car"),
    path("typeAccounts/", views.type_accounts, name="type_accounts"),
    path("systemVariables/<str:variable>", views.system_variables, name="system_variables"),
    path("festiveTheme", views.festive_theme, name="festive_theme"),
    path("systemVariablesGroup/<str:variable>", views.system_variables_group, name="system_variables_group"),
    path("sendEmail/", views.sendEmail, name="sendEmail"),
    path("manageFile/", views.manageFile, name="manageFile"),
    path("confirmSaleEpayco/", views.request_api_epayco, name="request_api_epayco"),
    path("clearCache/", views.clear_cache, name="clear_cache"),
    path("boldWebHook/", views.bold_webhook, name="bold_webhook"),
    path("generateHashBold/", views.generate_hash_bold, name="generate_hash_bold"),
    path("confirmSaleBold/", views.confirm_sale_bold, name="confirm_sale_bold"),
    path("sistecreditoCreate/", views.sistecredito_create, name="sistecredito_create"),
    path("sistecreditoWebhook/", views.sistecredito_webhook, name="sistecredito_webhook"),
    path("confirmSaleSistecredito/", views.confirm_sale_sistecredito, name="confirm_sale_sistecredito"),
    path("transferenciaCreate/", views.transferencia_create, name="transferencia_create"),
    path("transferenciaConfirmarEnvio/", views.transferencia_confirmar_envio, name="transferencia_confirmar_envio"),
    path("transferenciaStatus/", views.transferencia_status, name="transferencia_status"),
    path("transferenciaWebhook/", views.transferencia_webhook, name="transferencia_webhook"),
    # Cuotas y reserva (ver docs/cuotas-y-reserva.md §4.4): pago de cuotas
    # siguientes. La creación del plan y su primera cuota se hacen en el
    # checkout normal (confirm_sale); estos endpoints solo cobran cuotas ya
    # existentes.
    path("planes/cuotaTransferenciaCreate/", views_planes.cuota_transferencia_create,
        name="cuota_transferencia_create"),
    path("planes/cuotaBoldHash/", views_planes.cuota_bold_hash, name="cuota_bold_hash"),
    # Cambio de producto (ver products/cambios.py): pago de la diferencia con el enlace del cliente.
    path("cambios/porToken/<str:token>/", views_cambios.cambio_por_token, name="cambio_por_token"),
    path("cambios/transferenciaCreate/", views_cambios.cambio_transferencia_create,
        name="cambio_transferencia_create"),
    path("cambios/boldHash/", views_cambios.cambio_bold_hash, name="cambio_bold_hash"),
    # Beneficios aliados: ver products/alianzas.py
    path("beneficios-aliados/", views_alianzas.beneficios_aliados, name="beneficios_aliados"),
    path("beneficios-aliados/<int:aliado_id>/apertura/", views_alianzas.apertura_aliado,
        name="apertura_aliado"),
]