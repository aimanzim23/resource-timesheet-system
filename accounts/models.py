from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Project user. Extends Django's AbstractUser with a single business role."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        PROJECT_MANAGER = "PROJECT_MANAGER", "Project Manager"
        CONSULTANT = "CONSULTANT", "Consultant"

    # Least privilege by default: a user with no explicit role is a consultant.
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CONSULTANT)

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"
