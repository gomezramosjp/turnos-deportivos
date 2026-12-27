import pytest

from app.validaciones import limpiar_telefono


@pytest.mark.parametrize("texto", [
    "2644182527", "264 418 2527", "9 264 418 2527", "0264 418 2527",
    "54 264 418 2527", "+54 9 264 418-2527",
])
def test_el_celular_se_acepta_con_o_sin_prefijo(texto):
    assert limpiar_telefono(texto) == "2644182527"


@pytest.mark.parametrize("texto", ["264418252", "26441825277", "264 15 418 2527", "2222222222", "juan"])
def test_celular_invalido(texto):
    assert limpiar_telefono(texto) is None
