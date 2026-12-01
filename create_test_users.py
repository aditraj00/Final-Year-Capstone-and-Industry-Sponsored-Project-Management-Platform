import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from accounts.models import User

users = [
    ("student1", "student1@test.com", "Aman", "Raj", "Aman@Cap2026!", "STUDENT"),
    ("student2", "student2@test.com", "Rahul", "Sharma", "Rahul@Cap2026!", "STUDENT"),
    ("student3", "student3@test.com", "Priya", "Verma", "Priya@Cap2026!", "STUDENT"),
    ("faculty1", "faculty1@test.com", "Neha", "Kapoor", "Neha@Fac2026!", "FACULTY"),
    ("coordinator1", "coordinator1@test.com", "Rohan", "Mehta", "Rohan@Coord2026!", "COORDINATOR"),
    ("examiner1", "examiner1@test.com", "Ankit", "Singh", "Ankit@Exam2026!", "EXAMINER"),
    ("sponsor1", "sponsor1@test.com", "Karan", "Malhotra", "Karan@Spon2026!", "SPONSOR"),
]

for username, email, first, last, password, role in users:
    user, created = User.objects.get_or_create(
        username=username,
        defaults={
            "email": email,
            "first_name": first,
            "last_name": last,
            "role": role,
            "is_active": True,
            "is_staff": False,
            "is_superuser": False,
        },
    )

    if created:
        user.set_password(password)
        user.save()
        print(f"Created {username} - {role}")
    else:
        print(f"Already exists: {username}")