"""Functional interoperability test using a disposable self-signed local identity."""
import os,sys,tempfile,subprocess,secrets
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agentweather.hopsworks_compat import convert_keystores
from cryptography import x509
from cryptography.hazmat.primitives.serialization import load_pem_private_key
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);password=secrets.token_urlsafe(20);env={**os.environ,'AW_TEST_PASSWORD':password}
    command=['keytool','-genkeypair','-alias','test','-keyalg','RSA','-keysize','2048','-validity','1','-dname','CN=AgentWeather local interoperability test','-keystore',str(root/'identity.jks'),'-storetype','JKS','-storepass:env','AW_TEST_PASSWORD','-keypass:env','AW_TEST_PASSWORD']
    result=subprocess.run(command,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    assert result.returncode==0
    ca,cert,key=convert_keystores(root/'identity.jks',password,root/'identity.jks',password,'test')
    private=load_pem_private_key(Path(key).read_bytes(),None);certificate=x509.load_pem_x509_certificate(Path(cert).read_bytes())
    assert private.public_key().public_numbers()==certificate.public_key().public_numbers()
    assert Path(key).stat().st_mode & 0o777==0o600
    print('JKS interoperability round trip PASS; key/certificate match PASS; private file permissions 0600 PASS')
