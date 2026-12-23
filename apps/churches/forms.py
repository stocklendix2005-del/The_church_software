from django import forms

from apps.accounts.forms import BootstrapFormMixin

from .models import Church

MAX_LOGO_BYTES = 2 * 1024 * 1024


class ChurchProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Explicit field list: status, slug, registration number and counters can NOT be
    set through this form, so extra POST keys are ignored (no mass assignment)."""

    class Meta:
        model = Church
        fields = ["name", "description", "location", "contact_email", "contact_phone", "logo"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and hasattr(logo, "size") and logo.size > MAX_LOGO_BYTES:
            raise forms.ValidationError("The logo must be 2 MB or smaller.")
        return logo
