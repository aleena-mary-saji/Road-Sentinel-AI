from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user

from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        import re

        if not username or not email or not password or not phone:
            flash("Username, email, phone, and password are required.", "error")
            return render_template("register.html", username=username, email=email, phone=phone)

        if not re.match(r"^\d{10}$", phone):
            flash("Phone number must be exactly 10 digits.", "error")
            return render_template("register.html", username=username, email=email, phone=phone)

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html", username=username, email=email, phone=phone)

        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return render_template("register.html", username=username, email=email, phone=phone)

        existing = User.query.filter(
            (User.Username == username) | (User.Email == email)
        ).first()
        if existing:
            flash("That username or email is already registered.", "error")
            return render_template("register.html", username=username, email=email, phone=phone)

        user = User(Username=username, Email=email, Phone=phone)
        user.set_password(password)

        # The very first account created becomes an admin automatically,
        # so there's always at least one admin without manual DB editing.
        if User.query.count() == 0:
            user.Role = "Admin"

        db.session.add(user)
        db.session.commit()

        flash("Account created. You can log in now.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter(
            (User.Username == identifier) | (User.Email == identifier)
        ).first()

        if user and user.check_password(password):
            if not user.is_active_account:
                flash("This account has been disabled. Contact an admin.", "error")
                return render_template("login.html")

            login_user(user)
            flash(f"Welcome back, {user.Username}.", "success")
            if user.is_admin:
                return redirect(url_for("admin.dashboard"))
            return redirect(url_for("main.dashboard"))

        flash("Incorrect username or password.", "error")

    return render_template("login.html")


@auth_bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You've been signed out.", "success")
    return redirect(url_for("auth.login"))
