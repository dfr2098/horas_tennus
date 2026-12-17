"""Alta local exclusiva del operador. Nunca imprimir contraseñas."""
from getpass import getpass
import time
import psycopg
import pyotp
from .security import audit, cipher, hasher


def create_company(db, name, rfc, login, password, seed, step=None):
    company = db.execute("""INSERT INTO hora.company(legal_name,rfc)
        VALUES (%s,%s) RETURNING id""", (name,rfc)).fetchone()[0]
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
    login = input("Usuario administrador: ").strip().lower()
    if not name or not re.fullmatch(r"[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}",rfc) or not re.fullmatch(r"[a-z0-9._@+-]{3,80}",login):
        raise SystemExit("Revisa nombre, formato del RFC y usuario")
    password = getpass("Contraseña (15–128 caracteres): ")
    if not password.strip() or not 15 <= len(password) <= 128 or password != getpass("Repetir contraseña: "):
        raise SystemExit("Contraseña inválida o diferente")
    seed = pyotp.random_base32()
    print("Registra esta clave privada en tu autenticador TOTP y limpia la terminal:",seed)
    code = getpass("Código de seis dígitos: ")
    step = int(time.time()) // 30
    if not pyotp.TOTP(seed).verify(code, for_time=step * 30):
        raise SystemExit("Código incorrecto. Alta cancelada")
    with psycopg.connect() as db:
        company = create_company(db,name,rfc,login,password,seed,step)
    print("Empresa creada. Guarda el ID para iniciar sesión:", company)
