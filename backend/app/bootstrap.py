"""Alta local exclusiva del operador. Nunca imprimir contraseñas."""
from getpass import getpass
import time
import psycopg
import pyotp
from .security import audit, cipher, hasher


def create_company(db, name, rfc, login, password, seed, step=None, code=None):
    company = db.execute("""INSERT INTO hora.company(legal_name,rfc,code)
        VALUES (%s,%s,%s) RETURNING id""", (name,rfc,code)).fetchone()[0]
    account = db.execute("""INSERT INTO hora.account(company_id,login_ref,password_hash,otp_key,otp_step)
        VALUES (%s,%s,%s,%s,%s) RETURNING id""",
        (company,login,hasher.hash(password),cipher().encrypt(seed.encode()),step)).fetchone()[0]
    db.execute("""INSERT INTO hora.role_grant(company_id,account_id,role_name,valid)
        VALUES (%s,%s,'admin',tstzrange(now(),NULL))""",(company,account))
    audit(db, company, account, "company.created", company)
    return company


if __name__ == "__main__":
    import re
    name = input("Razón social: ").strip()
    rfc = input("RFC: ").strip().upper()
    code = input("Código corto de empresa para iniciar sesión (minúsculas, números y guion): ").strip().lower()
    login = input("Usuario administrador: ").strip().lower()
    if (not name or not re.fullmatch(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}",rfc)
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,31}",code)
            or not re.fullmatch(r"[a-z0-9._@+-]{3,80}",login)):
        raise SystemExit("Revisa nombre, formato del RFC, código de empresa y usuario")
    password = getpass("Contraseña (15–128 caracteres): ")
    if not password.strip() or not 15 <= len(password) <= 128 or password != getpass("Repetir contraseña: "):
        raise SystemExit("Contraseña inválida o diferente")
    seed = pyotp.random_base32()
    print("Registra esta clave privada en tu autenticador TOTP y limpia la terminal:",seed)
    code_otp = getpass("Código de seis dígitos: ")
    step = int(time.time()) // 30
    if not pyotp.TOTP(seed).verify(code_otp, for_time=step * 30):
        raise SystemExit("Código incorrecto. Alta cancelada")
    try:
        with psycopg.connect() as db:
            company = create_company(db,name,rfc,login,password,seed,step,code)
    except psycopg.errors.UniqueViolation:
        raise SystemExit("Ese código de empresa ya existe. Alta cancelada") from None
    print("Empresa creada. Entra en http://127.0.0.1:18080/entrar con el código:", code)
    print("ID para la API:", company)
