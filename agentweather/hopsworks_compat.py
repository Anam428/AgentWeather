"""JKS-to-PEM interoperability fallback using standard Java and cryptography tools.

Only handles pyjks' absent optional ASN.1 parameters error. TLS verification is
unchanged. Passwords use child-process environment variables, never command args.
"""
import os,re,secrets,subprocess,tempfile
from pathlib import Path

def convert_keystores(keystore_path,keystore_pw,truststore_path,truststore_pw,prefix):
    from cryptography.hazmat.primitives.serialization import pkcs12,Encoding,PrivateFormat,NoEncryption
    environment=dict(os.environ)
    environment['AW_SOURCE_STORE_PASSWORD']=keystore_pw
    environment['AW_TRUST_STORE_PASSWORD']=truststore_pw
    environment['AW_DEST_STORE_PASSWORD']=secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix='aw-jks-') as temp:
        converted=Path(temp)/'client.p12'
        args=['keytool','-importkeystore','-srckeystore',str(keystore_path),'-srcstoretype','JKS','-srcstorepass:env','AW_SOURCE_STORE_PASSWORD','-destkeystore',str(converted),'-deststoretype','PKCS12','-deststorepass:env','AW_DEST_STORE_PASSWORD','-noprompt']
        proc=subprocess.run(args,env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
        if proc.returncode:raise RuntimeError('Standard keytool JKS conversion failed. Sensitive process output suppressed.')
        private,leaf,chain=pkcs12.load_key_and_certificates(converted.read_bytes(),environment['AW_DEST_STORE_PASSWORD'].encode())
        if private is None or leaf is None:raise RuntimeError('Converted client identity is incomplete')
        trust=subprocess.run(['keytool','-list','-rfc','-keystore',str(truststore_path),'-storepass:env','AW_TRUST_STORE_PASSWORD'],env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
        if trust.returncode:raise RuntimeError('Standard keytool truststore export failed. Sensitive process output suppressed.')
        anchors=re.findall(b'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----',trust.stdout,re.S)
        destination=Path(keystore_path).parent
        ca=destination/(str(prefix)+'_aw_ca.pem');cert=destination/(str(prefix)+'_aw_cert.pem');key=destination/(str(prefix)+'_aw_key.pem')
        pem_chain=b''.join(c.public_bytes(Encoding.PEM) for c in (chain or []))
        outputs=[(ca,pem_chain+b'\n'.join(anchors)),(cert,leaf.public_bytes(Encoding.PEM)+pem_chain),(key,private.private_bytes(Encoding.PEM,PrivateFormat.PKCS8,NoEncryption()))]
        for path,data in outputs:
            descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(descriptor,'wb') as handle:handle.write(data)
        return str(ca),str(cert),str(key)

def install():
    from hopsworks_common.client.base import Client
    if getattr(Client._write_pem,'_agentweather_compat',False):return
    original=Client._write_pem
    def compatible(self,keystore_path,keystore_pw,truststore_path,truststore_pw,prefix):
        try:return original(self,keystore_path,keystore_pw,truststore_path,truststore_pw,prefix)
        except Exception as exc:
            if type(exc).__name__!='PyAsn1Error':raise
            return convert_keystores(keystore_path,keystore_pw,truststore_path,truststore_pw,prefix)
    compatible._agentweather_compat=True
    Client._write_pem=compatible
