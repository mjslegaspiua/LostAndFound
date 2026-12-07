from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm
from django.contrib.auth.models import User
from django.utils import timezone

from .models import Category, ClaimRequest, LostFoundItem


def _clean_min_length(value, min_len, message):
    cleaned = (value or '').strip()
    if len(cleaned) < min_len:
        raise forms.ValidationError(message)
    return cleaned


def _validate_past_or_today(date_value):
    if date_value and date_value > timezone.localdate():
        raise forms.ValidationError('Date reported cannot be in the future.')
    return date_value


def _validate_image_size(image, label='Image'):
    max_mb = getattr(settings, 'MAX_UPLOAD_IMAGE_MB', 5)
    if image and hasattr(image, 'size') and image.size > max_mb * 1024 * 1024:
        raise forms.ValidationError(f'{label} file size must not exceed {max_mb} MB.')
    return image


def _active_staff_queryset():
    return User.objects.filter(is_staff=True, is_active=True).order_by('username')


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label='Username',
        widget=forms.TextInput(
            attrs={
                'id': 'id_username',
                'class': 'form-control',
                'placeholder': 'Enter your username',
                'autocomplete': 'username',
                'autofocus': True,
            }
        ),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'id': 'id_password',
                'class': 'form-control',
                'placeholder': 'Enter your password',
                'autocomplete': 'current-password',
            }
        ),
    )


class RegisterForm(UserCreationForm):
    username = forms.CharField(
        label='Username',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'id': 'id_username',
                'class': 'form-control',
                'placeholder': 'Choose a username',
                'autocomplete': 'username',
                'autofocus': True,
            }
        ),
    )
    first_name = forms.CharField(
        label='First Name',
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={
                'id': 'id_first_name',
                'class': 'form-control',
                'placeholder': 'First name (optional)',
            }
        ),
    )
    last_name = forms.CharField(
        label='Last Name',
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={
                'id': 'id_last_name',
                'class': 'form-control',
                'placeholder': 'Last name (optional)',
            }
        ),
    )
    email = forms.EmailField(
        label='UA Email Address',
        required=False,
        widget=forms.EmailInput(
            attrs={
                'id': 'id_email',
                'class': 'form-control',
                'placeholder': 'name@ua.edu.ph (optional)',
                'autocomplete': 'email',
            }
        ),
    )
    password1 = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'id': 'id_password1',
                'class': 'form-control',
                'placeholder': 'Create a password',
                'autocomplete': 'new-password',
            }
        ),
    )
    password2 = forms.CharField(
        label='Confirm Password',
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                'id': 'id_password2',
                'class': 'form-control',
                'placeholder': 'Re-enter your password',
                'autocomplete': 'new-password',
            }
        ),
    )

    class Meta:
        model = User
        fields = ('username', 'first_name', 'last_name', 'email', 'password1', 'password2')


class LostFoundItemForm(forms.ModelForm):
    class Meta:
        model = LostFoundItem
        fields = [
            'title',
            'category',
            'report_type',
            'status',
            'location',
            'date_reported',
            'description',
            'verification_hint',
            'image',
        ]
        widgets = {
            'title': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'e.g. Black Leather Wallet, UA Student ID',
                }
            ),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'report_type': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'location': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'e.g. UA Library, Main Canteen, Building A',
                }
            ),
            'date_reported': forms.DateInput(
                attrs={
                    'class': 'form-control',
                    'type': 'date',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 4,
                    'placeholder': 'Provide key details such as color, brand, and where the item was found or lost.',
                }
            ),
            'verification_hint': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'Question or detail only the real owner would know',
                }
            ),
            'image': forms.FileInput(
                attrs={
                    'class': 'form-control',
                    'accept': 'image/*',
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].empty_label = 'Select a category'
        if not self.instance.pk:
            self.fields['date_reported'].initial = timezone.localdate()
            self.fields['status'].initial = LostFoundItem.STATUS_UNCLAIMED
        self.fields['remove_image'] = forms.BooleanField(
            required=False,
            label='Remove current image',
            widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_remove_image'}),
        )

    def clean_title(self):
        return _clean_min_length(
            self.cleaned_data.get('title'),
            3,
            'Item title must be at least 3 characters long.',
        )

    def clean_location(self):
        return _clean_min_length(
            self.cleaned_data.get('location'),
            2,
            'Please enter a valid campus location.',
        )

    def clean_date_reported(self):
        return _validate_past_or_today(self.cleaned_data.get('date_reported'))

    def clean_description(self):
        return _clean_min_length(
            self.cleaned_data.get('description'),
            10,
            'Please provide at least 10 characters describing the item.',
        )

    def clean_verification_hint(self):
        return _clean_min_length(
            self.cleaned_data.get('verification_hint'),
            5,
            'Verification hint must be at least 5 characters long.',
        )

    def clean_image(self):
        return _validate_image_size(self.cleaned_data.get('image'), label='Image')


class ClaimRequestForm(forms.ModelForm):
    class Meta:
        model = ClaimRequest
        fields = ['proof_description', 'proof_image']
        labels = {
            'proof_description': 'Proof of Ownership',
            'proof_image': 'Supporting Proof Photo (Optional)',
        }
        widgets = {
            'proof_description': forms.Textarea(
                attrs={
                    'id': 'id_proof_description',
                    'class': 'form-control',
                    'rows': 3,
                    'placeholder': 'Answer the verification hint and describe distinguishing details to prove ownership...',
                }
            ),
            'proof_image': forms.ClearableFileInput(
                attrs={
                    'id': 'id_proof_image',
                    'class': 'form-control form-control-sm',
                    'accept': 'image/*',
                }
            ),
        }

    def clean_proof_description(self):
        return _clean_min_length(
            self.cleaned_data.get('proof_description'),
            10,
            'Please provide at least 10 characters explaining your proof of ownership.',
        )

    def clean_proof_image(self):
        return _validate_image_size(self.cleaned_data.get('proof_image'), label='Proof image')


class ReceiveItemForm(forms.ModelForm):
    received_at = forms.DateTimeField(
        label='Date & Time Received',
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M',
            attrs={
                'id': 'id_received_at',
                'class': 'form-control',
                'type': 'datetime-local',
            },
        ),
    )
    received_by = forms.ModelChoiceField(
        label='Receiving Admin',
        queryset=_active_staff_queryset(),
        widget=forms.Select(attrs={'id': 'id_received_by', 'class': 'form-select'}),
    )

    class Meta:
        model = LostFoundItem
        fields = [
            'title',
            'category',
            'report_type',
            'location',
            'date_reported',
            'turned_in_by',
            'storage_location',
            'received_at',
            'received_by',
            'description',
            'verification_hint',
            'image',
        ]
        widgets = {
            'title': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'e.g. Black Leather Wallet'}
            ),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'report_type': forms.Select(attrs={'class': 'form-select'}),
            'location': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Where on campus it was found'}
            ),
            'date_reported': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'turned_in_by': forms.TextInput(
                attrs={
                    'id': 'id_turned_in_by',
                    'class': 'form-control',
                    'placeholder': 'Name or ID of finder / guard / person turning it in',
                }
            ),
            'storage_location': forms.TextInput(
                attrs={
                    'id': 'id_storage_location',
                    'class': 'form-control',
                    'placeholder': 'e.g. OSA Storage Shelf B-2',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'class': 'form-control',
                    'rows': 3,
                    'placeholder': 'Public description of appearance, color, brand, and condition.',
                }
            ),
            'verification_hint': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'Private verification prompt only the true owner can answer',
                }
            ),
            'image': forms.ClearableFileInput(
                attrs={'class': 'form-control', 'accept': 'image/*'}
            ),
        }

    def __init__(self, *args, **kwargs):
        current_user = kwargs.pop('current_user', None)
        super().__init__(*args, **kwargs)
        self.fields['category'].empty_label = 'Select a category'
        self.fields['received_by'].queryset = _active_staff_queryset()
        self.fields['report_type'].initial = LostFoundItem.REPORT_TYPE_FOUND
        self.fields['date_reported'].initial = timezone.localdate()
        self.fields['received_at'].initial = timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        if current_user and current_user.is_staff:
            self.fields['received_by'].initial = current_user.pk

    def clean_title(self):
        return _clean_min_length(
            self.cleaned_data.get('title'),
            3,
            'Item title must be at least 3 characters long.',
        )

    def clean_location(self):
        return _clean_min_length(
            self.cleaned_data.get('location'),
            2,
            'Please enter a valid campus location.',
        )

    def clean_turned_in_by(self):
        return _clean_min_length(
            self.cleaned_data.get('turned_in_by'),
            2,
            'Please record who turned in the item.',
        )

    def clean_storage_location(self):
        return _clean_min_length(
            self.cleaned_data.get('storage_location'),
            2,
            'Please specify the storage location.',
        )

    def clean_date_reported(self):
        return _validate_past_or_today(self.cleaned_data.get('date_reported'))

    def clean_description(self):
        return _clean_min_length(
            self.cleaned_data.get('description'),
            10,
            'Please provide at least 10 characters describing the item.',
        )

    def clean_verification_hint(self):
        return _clean_min_length(
            self.cleaned_data.get('verification_hint'),
            5,
            'Verification hint must be at least 5 characters long.',
        )

    def clean_image(self):
        return _validate_image_size(self.cleaned_data.get('image'), label='Image')


class ReceiveExistingItemForm(forms.Form):
    """Record receiving/custody details for an item that was previously reported."""

    turned_in_by = forms.CharField(
        label='Turned In By',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'id': 'id_turned_in_by',
                'class': 'form-control',
                'placeholder': 'Name or ID of finder / guard / person turning it in',
            }
        ),
    )
    storage_location = forms.CharField(
        label='Storage Location',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'id': 'id_storage_location',
                'class': 'form-control',
                'placeholder': 'e.g. OSA Storage Shelf B-2',
            }
        ),
    )
    received_at = forms.DateTimeField(
        label='Date & Time Received',
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M',
            attrs={
                'id': 'id_received_at',
                'class': 'form-control',
                'type': 'datetime-local',
            },
        ),
    )
    received_by = forms.ModelChoiceField(
        label='Receiving Admin',
        queryset=_active_staff_queryset(),
        widget=forms.Select(attrs={'id': 'id_received_by', 'class': 'form-select'}),
    )
    image = forms.ImageField(
        label='Photographic Identification (Optional)',
        required=False,
        widget=forms.FileInput(attrs={'id': 'id_image', 'class': 'form-control', 'accept': 'image/*'}),
    )

    def __init__(self, *args, **kwargs):
        current_user = kwargs.pop('current_user', None)
        super().__init__(*args, **kwargs)
        self.fields['received_by'].queryset = _active_staff_queryset()
        self.fields['received_at'].initial = timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        if current_user and current_user.is_staff:
            self.fields['received_by'].initial = current_user.pk

    def clean_turned_in_by(self):
        return _clean_min_length(
            self.cleaned_data.get('turned_in_by'),
            2,
            'Please record who turned in the item.',
        )

    def clean_storage_location(self):
        return _clean_min_length(
            self.cleaned_data.get('storage_location'),
            2,
            'Please specify the storage location.',
        )

    def clean_image(self):
        return _validate_image_size(self.cleaned_data.get('image'), label='Image')


class ReleaseItemForm(forms.Form):
    released_to_name = forms.CharField(
        label='Claimer Full Name (Private)',
        max_length=150,
        widget=forms.TextInput(
            attrs={
                'id': 'id_released_to_name',
                'class': 'form-control',
                'placeholder': 'Full name of verified owner / claimer',
            }
        ),
    )
    released_to_id = forms.CharField(
        label='Claimer ID / Student No. (Private)',
        max_length=100,
        widget=forms.TextInput(
            attrs={
                'id': 'id_released_to_id',
                'class': 'form-control',
                'placeholder': 'e.g. UA-2023-01425 or Government ID No.',
            }
        ),
    )
    released_at = forms.DateTimeField(
        label='Date & Time Released',
        input_formats=['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'],
        widget=forms.DateTimeInput(
            format='%Y-%m-%dT%H:%M',
            attrs={
                'id': 'id_released_at',
                'class': 'form-control',
                'type': 'datetime-local',
            },
        ),
    )
    released_by = forms.ModelChoiceField(
        label='Releasing Admin',
        queryset=_active_staff_queryset(),
        widget=forms.Select(attrs={'id': 'id_released_by', 'class': 'form-select'}),
    )
    verification_notes = forms.CharField(
        label='Verification Result Notes',
        required=False,
        widget=forms.Textarea(
            attrs={
                'id': 'id_verification_notes',
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Notes confirming how ownership characteristics/proof matched...',
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        current_user = kwargs.pop('current_user', None)
        super().__init__(*args, **kwargs)
        self.fields['released_by'].queryset = _active_staff_queryset()
        self.fields['released_at'].initial = timezone.localtime().strftime('%Y-%m-%dT%H:%M')
        if current_user and current_user.is_staff:
            self.fields['released_by'].initial = current_user.pk

    def clean_released_to_name(self):
        return _clean_min_length(
            self.cleaned_data.get('released_to_name'),
            2,
            'Please enter the claimer full name.',
        )

    def clean_released_to_id(self):
        return _clean_min_length(
            self.cleaned_data.get('released_to_id'),
            2,
            'Please enter the claimer ID number.',
        )


class PortalPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field_name in ('old_password', 'new_password1', 'new_password2'):
            self.fields[field_name].widget.attrs.update({'class': 'form-control'})


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name', 'description']
        widgets = {
            'name': forms.TextInput(
                attrs={
                    'id': 'id_category_name',
                    'class': 'form-control',
                    'placeholder': 'e.g. Keys & Access Cards',
                }
            ),
            'description': forms.Textarea(
                attrs={
                    'id': 'id_category_description',
                    'class': 'form-control',
                    'rows': 2,
                    'placeholder': 'Brief description of items in this category (optional)',
                }
            ),
        }

    def clean_name(self):
        name = (self.cleaned_data.get('name') or '').strip()
        if len(name) < 2:
            raise forms.ValidationError('Category name must be at least 2 characters long.')
        if Category.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError('A category with this name already exists.')
        return name
