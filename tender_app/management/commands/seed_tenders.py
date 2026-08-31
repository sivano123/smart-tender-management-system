from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.db import transaction
from django.utils import timezone

from tender_app.models import Payment, Tender


DEMO_PREFIX = "[DEMO]"
ORGANIZATION_USERNAME = "organ"

STATE_DISTRIBUTION = {
    "Kerala": 15,
    "Tamil Nadu": 15,
    "Karnataka": 15,
    "Maharashtra": 15,
    "Gujarat": 10,
    "Delhi": 10,
    "Rajasthan": 10,
    "West Bengal": 10,
}

STATE_LOCATIONS = {
    "Kerala": ["Kochi", "Thiruvananthapuram", "Kozhikode", "Thrissur", "Kollam"],
    "Tamil Nadu": ["Chennai", "Coimbatore", "Madurai", "Salem", "Tiruchirappalli"],
    "Karnataka": ["Bengaluru", "Mysuru", "Hubli", "Mangaluru", "Belagavi"],
    "Maharashtra": ["Mumbai", "Pune", "Nagpur", "Nashik", "Aurangabad"],
    "Gujarat": ["Ahmedabad", "Surat", "Vadodara", "Rajkot"],
    "Delhi": ["New Delhi", "Dwarka", "Rohini", "Saket"],
    "Rajasthan": ["Jaipur", "Udaipur", "Jodhpur", "Kota"],
    "West Bengal": ["Kolkata", "Howrah", "Durgapur", "Siliguri"],
}

CATEGORY_BUDGETS = {
    "Construction": (1000000, 50000000),
    "IT": (200000, 15000000),
    "Electrical": (300000, 20000000),
    "Services": (100000, 5000000),
    "Others": (50000, 10000000),
}

TITLE_TEMPLATES = {
    "Construction": [
        "Smart City Road Development Project",
        "Municipal Building Renovation",
        "Water Supply Infrastructure Upgrade",
        "Public Health Center Construction",
        "Urban Drainage Network Improvement",
        "Government School Building Extension",
        "Bridge Rehabilitation and Safety Works",
        "Bus Terminal Modernization Project",
    ],
    "IT": [
        "Government School ERP System",
        "Government Data Center Setup",
        "Smart Traffic Management System",
        "Citizen Service Portal Development",
        "Municipal Records Digitization System",
        "E-Governance Helpdesk Platform",
        "Public Works Asset Tracking System",
        "Hospital Management Software Upgrade",
    ],
    "Electrical": [
        "Solar Power Plant Setup",
        "Street Light Modernization",
        "CCTV Surveillance Installation",
        "Government Office Electrical Upgrade",
        "Public Park High Mast Lighting",
        "Substation Maintenance and Panel Replacement",
        "Smart Meter Installation Program",
        "Emergency Power Backup System",
    ],
    "Services": [
        "Hospital Facility Management Services",
        "Municipal Solid Waste Collection Services",
        "Government Office Housekeeping Contract",
        "Public Transport Maintenance Services",
        "City Park Landscaping Services",
        "School Nutrition Logistics Services",
        "Water Quality Testing Services",
        "Public Grievance Call Center Operations",
    ],
    "Others": [
        "Hospital Equipment Procurement",
        "School Furniture Supply",
        "Public Library Resource Procurement",
        "Disaster Response Equipment Supply",
        "Municipal Vehicle Procurement",
        "Laboratory Equipment Procurement",
        "Community Health Outreach Materials",
        "Public Safety Equipment Supply",
    ],
}

CATEGORIES = ["Construction", "IT", "Electrical", "Services", "Others"]


class Command(BaseCommand):
    help = "Seed exactly 100 paid active demo tenders assigned to the organ organization account."

    def handle(self, *args, **options):
        existing_count = Tender.objects.filter(title__startswith=DEMO_PREFIX).count()
        if existing_count:
            self.stdout.write(
                self.style.WARNING(
                    f"Demo tenders already exist ({existing_count}). No new tenders inserted."
                )
            )
            return

        try:
            organization = User.objects.get(username=ORGANIZATION_USERNAME)
        except User.DoesNotExist as exc:
            raise CommandError(
                'Organization account with username "organ" was not found. '
                "Create that account before running this command."
            ) from exc

        today = timezone.localdate()
        now = timezone.now()
        tenders = []
        category_index = 0
        category_counts = {category: 0 for category in CATEGORIES}
        global_index = 0

        for state, state_total in STATE_DISTRIBUTION.items():
            locations = STATE_LOCATIONS[state]
            for state_index in range(state_total):
                category = CATEGORIES[category_index % len(CATEGORIES)]
                title_index = category_counts[category] % len(TITLE_TEMPLATES[category])
                title_base = TITLE_TEMPLATES[category][title_index]
                location = locations[state_index % len(locations)]
                min_budget, max_budget = CATEGORY_BUDGETS[category]
                budget = self._budget_for(category, state_index, global_index, min_budget, max_budget)
                deadline = today + timedelta(days=15 + ((global_index * 7) % 106))

                tenders.append(
                    {
                        "user_id": organization.id,
                        "title": f"{DEMO_PREFIX} {title_base} - {location}",
                        "description": self._description(title_base, category, state, location),
                        "category": category,
                        "budget": budget,
                        "state": state,
                        "location": location,
                        "deadline": deadline,
                        "status": "Active",
                        "published_at": now,
                        "updated_at": now,
                        "document": "",
                    }
                )
                category_index += 1
                category_counts[category] += 1
                global_index += 1

        if len(tenders) != 100:
            raise CommandError(f"Expected 100 tenders, prepared {len(tenders)}.")

        with transaction.atomic():
            self._insert_tenders(tenders)
            created_tenders = Tender.objects.filter(title__startswith=DEMO_PREFIX, user=organization)
            Payment.objects.bulk_create([
                Payment(
                    tender=tender,
                    user=organization,
                    amount=150,
                    payment_status=Payment.STATUS_SUCCESS,
                    payment_date=now,
                    payment_method="Demo Payment",
                )
                for tender in created_tenders
            ])

        self.stdout.write(self.style.SUCCESS("Inserted: 100 tenders"))
        for state, count in STATE_DISTRIBUTION.items():
            self.stdout.write(f"{state}: {count}")

    def _budget_for(self, category, state_index, global_index, min_budget, max_budget):
        step_count = 11
        spread = max_budget - min_budget
        stepped_value = min_budget + ((state_index + global_index) % step_count) * (spread // step_count)
        category_offsets = {
            "Construction": 25000,
            "IT": 10000,
            "Electrical": 15000,
            "Services": 5000,
            "Others": 2500,
        }
        value = stepped_value + category_offsets[category] * ((global_index % 5) + 1)
        return min(value, max_budget)

    def _description(self, title, category, state, location):
        return (
            f"{title} for {location}, {state}. The scope includes planning, procurement, "
            f"implementation, quality assurance, documentation, and handover for a government "
            f"{category.lower()} tender. Bidders must provide a detailed technical approach, "
            "delivery schedule, compliance documents, and post-implementation support plan."
        )

    def _insert_tenders(self, tenders):
        table_name = Tender._meta.db_table
        model_columns = {field.column for field in Tender._meta.fields}
        schema_columns = self._table_columns(table_name)

        rows = []
        insert_columns = []
        for column in schema_columns:
            if column == Tender._meta.pk.column:
                continue
            if column in model_columns or column in self._schema_only_defaults():
                insert_columns.append(column)

        for tender in tenders:
            row = []
            for column in insert_columns:
                row.append(tender.get(column, self._schema_only_defaults().get(column)))
            rows.append(row)

        quoted_table = connection.ops.quote_name(table_name)
        quoted_columns = ", ".join(connection.ops.quote_name(column) for column in insert_columns)
        placeholders = ", ".join(["%s"] * len(insert_columns))
        sql = f"INSERT INTO {quoted_table} ({quoted_columns}) VALUES ({placeholders})"

        with connection.cursor() as cursor:
            cursor.executemany(sql, rows)

    def _table_columns(self, table_name):
        with connection.cursor() as cursor:
            return [
                field.name
                for field in connection.introspection.get_table_description(cursor, table_name)
            ]

    def _schema_only_defaults(self):
        return {
            "industry": "General",
            "tender_type": "Public",
            "reminder_24h_sent": False,
            "reminder_3days_sent": False,
            "reminder_7days_sent": False,
        }
