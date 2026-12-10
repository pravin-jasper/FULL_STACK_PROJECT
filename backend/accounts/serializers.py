from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(max_length=150, write_only=True)
    password = serializers.CharField(write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["full_name", "email", "password", "confirm_password"]

    def validate_email(self, value):
        value = value.lower().strip()
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, data):
        if data["password"] != data["confirm_password"]:
            raise serializers.ValidationError({"confirm_password": "Passwords do not match."})
        validate_password(data["password"])
        return data

    def create(self, data):
        return User.objects.create_user(
            username=data["email"], email=data["email"],
            password=data["password"], first_name=data["full_name"])


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "is_staff"]
        read_only_fields = ["id", "email", "is_staff"]


class LoginSerializer(TokenObtainPairSerializer):
    """Login with email (stored as username) + password; also returns the role."""
    def validate(self, attrs):
        attrs["username"] = attrs["username"].lower().strip()
        data = super().validate(attrs)
        data["user"] = ProfileSerializer(self.user).data
        return data
