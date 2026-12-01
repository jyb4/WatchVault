from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User


class WatchVaultSignupForm(UserCreationForm):
    """A concise signup form with friendly, server-side validation."""

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username",)
        widgets = {
            "username": forms.TextInput(attrs={
                "autocomplete": "username",
                "placeholder": "Choose a username",
                "minlength": 3,
                "maxlength": 30,
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "3–30 characters. Letters, numbers, and @/./+/-/_ are allowed."
        self.fields["password1"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Create a password",
            "minlength": 8,
        })
        self.fields["password2"].widget.attrs.update({
            "autocomplete": "new-password",
            "placeholder": "Repeat your password",
            "minlength": 8,
        })
        self.fields["password1"].help_text = "Use at least 8 characters and avoid an easy-to-guess password."
        self.fields["password2"].help_text = "Must match the password above."

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if len(username) < 3:
            raise forms.ValidationError("Your username needs at least 3 characters.")
        return username
