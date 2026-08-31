from django.contrib import admin
from .models import Tender, Payment, Winner, Bid

admin.site.register(Tender)
admin.site.register(Payment)
admin.site.register(Winner)
admin.site.register(Bid)
