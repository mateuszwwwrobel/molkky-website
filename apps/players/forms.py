from django import forms

from .models import Player


class PlayerProfileForm(forms.ModelForm):
    class Meta:
        model = Player
        fields = ["first_name", "last_name", "club", "city", "bio", "is_public"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 4})}
