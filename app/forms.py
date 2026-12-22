from flask_wtf import FlaskForm
from wtforms import EmailField, PasswordField, StringField
from wtforms.validators import DataRequired, EqualTo, Length, Regexp

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class SignupForm(FlaskForm):
    email = EmailField(
        "Email",
        filters=[_strip],
        validators=[
            DataRequired(message="Email is required."),
            Length(max=254, message="Email is too long."),
            Regexp(EMAIL_PATTERN, message="Enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be 8 to 128 characters."),
        ],
    )
    confirm = PasswordField(
        "Confirm password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords do not match."),
        ],
    )


class LoginForm(FlaskForm):
    email = EmailField("Email", filters=[_strip], validators=[DataRequired(message="Email is required.")])
    password = PasswordField("Password", validators=[DataRequired(message="Password is required.")])


class ListNameForm(FlaskForm):
    name = StringField(
        "List name",
        render_kw={"placeholder": "New list name, e.g. Groceries"},
        filters=[_strip],
        validators=[
            DataRequired(message="List name is required."),
            Length(max=100, message="List name must be 100 characters or fewer."),
        ],
    )


class ItemForm(FlaskForm):
    text = StringField(
        "Item",
        render_kw={"placeholder": "Add an item, e.g. Buy milk"},
        filters=[_strip],
        validators=[
            DataRequired(message="Item text is required."),
            Length(max=500, message="Item text must be 500 characters or fewer."),
        ],
    )


class ConfirmForm(FlaskForm):
    """Empty form: only carries the CSRF token for destructive POSTs."""
