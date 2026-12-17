PYTHON ?= python3
acciones := estado iniciar detener reiniciar logs tablas sql modelo prompt crear-db migrar version probar-db empresa probar-acceso probar-web
.PHONY: menu $(acciones)
menu:
	@$(PYTHON) hora.py
$(acciones):
	@$(PYTHON) hora.py $@
