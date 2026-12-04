from django.db import models

# Create your models here.
from django.db import models
from django.contrib.auth.models import AbstractUser


class User(AbstractUser):

    ROLE_CHOICES = [
        ('STUDENT', 'Student'),
        ('FACULTY', 'Faculty'),
        ('COORDINATOR', 'Coordinator'),
        ('EXAMINER', 'Examiner'),
        ('SPONSOR', 'Sponsor'),
    ]

    role = models.CharField(
        max_length=20,
        choices=ROLE_CHOICES,
        default='STUDENT'
    )
    # Optional institutional grouping used for coordinator analytics.
    department = models.CharField(max_length=120, blank=True)

    def __str__(self):
        return f"{self.username} - {self.role}"
