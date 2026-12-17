"""Teste contra o WMS de verdade. Pulado por padrão (rede, servidor lento, CAR real).

Para rodar, aponte para um CAR que você tenha motivo legítimo de consultar:

    SICAR_WMS_CAR=PA-1500107-XXXXXXXX... pytest tests/test_wms_live.py -s

Nenhum código de CAR real fica no repositório.
"""

import os

import pytest

from sicar_pa.wms import consultar_imovel_wms

CAR = os.environ.get("SICAR_WMS_CAR")
pytestmark = pytest.mark.skipif(not CAR, reason="defina SICAR_WMS_CAR=<código do CAR> para rodar contra o WMS real")


def test_ficha_e_temas_do_imovel_real():
    imovel = consultar_imovel_wms(CAR)
    assert imovel.encontrado, imovel.avisos
    assert imovel.id_imovel and imovel.situacao and imovel.data_criacao
    assert imovel.geometria is not None
    por_status = {t.status for t in imovel.temas.values()}
    print({k: (t.status, t.area_ha) for k, t in imovel.temas.items()}, imovel.avisos)
    assert "ok" in por_status, "nenhum tema veio do WMS — conferir os avisos acima"
