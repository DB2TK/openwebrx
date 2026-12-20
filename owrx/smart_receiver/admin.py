# SPDX-License-Identifier: AGPL-3.0-or-later
"""Native authenticated admin routes and a minimal public profile projection."""
import hashlib
import hmac
import json
import logging
import secrets
from owrx.controllers import BodySizeError, Controller
from owrx.controllers.admin import AuthorizationMixin
from owrx.controllers.template import WebpageController
from owrx.config import Config
from . import configuration as cfg
from .guard import operation_gate

logger = logging.getLogger(__name__)
SECRET = secrets.token_bytes(32)
HEADERS = {'Cache-Control':'no-store, max-age=0', 'X-Content-Type-Options':'nosniff'}


def routes(static_route):
    return [static_route('/settings/smartreceiver', SmartReceiverAdmin),
            static_route('/settings/smartreceiver/data', SmartReceiverAdmin, options={'action':'dataAction'}),
            static_route('/settings/smartreceiver/data', SmartReceiverAdmin, method='POST', options={'action':'saveAction'}),
            static_route('/smartreceiver.json', SmartReceiverPublic)]


class JsonResponse:
    def respond(self, data, code=200):
        self.send_response(json.dumps(data, ensure_ascii=False), code=code,
                           content_type='application/json', headers=dict(HEADERS))


class SmartReceiverPublic(JsonResponse, Controller):
    def indexAction(self):
        try:
            data=cfg.load(); inventory=cfg.catalog()
            mapping,policy=cfg.project(data,inventory)
            # Public map contains only profiles already advertised by the receiver.
            from owrx.sdr import SdrService
            names=SdrService.getAvailableProfileNames()
            mapping={k:v for k,v in mapping.items() if names.get(k)==v['native_name']}
            # Disabled devices may optionally appear in the aggregate status, not in the profile selector.
            self.respond(dict(schema=1,profiles=mapping,settings=policy['settings'], revision=cfg.revision(data)))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            logger.exception('Public Smart Receiver configuration unavailable')
            self.respond({'error':'configuration_unavailable'},503)


class SmartReceiverAdmin(JsonResponse, AuthorizationMixin, WebpageController):
    def isAuthorized(self):
        return super().isAuthorized() and (self.request.isLocal() or Config.get()['allow_remote_config'])

    def csrf(self):
        return hmac.new(SECRET,self.request.cookies['owrx-session'].value.encode(),hashlib.sha256).hexdigest()

    def indexAction(self):
        self.send_response(self.render_template('plugins/receiver/smart_receiver/admin.html', **self.template_variables()),
                           headers={**HEADERS, 'X-Frame-Options':'DENY',
                                    'Content-Security-Policy':"frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})

    def dataAction(self):
        try:
            data=cfg.load(); inventory=cfg.catalog()
            self.respond({'configuration':data,'inventory':inventory,'revision':cfg.revision(data),'csrf':self.csrf(),
                          'persisted':cfg.data_path().exists(),'warnings':cfg.diagnostics(data,inventory)})
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            logger.exception('Unable to read Smart Receiver settings')
            self.respond({'error':'Cannot load configuration; inspect server log. No changes made.'},503)

    def saveAction(self):
        token=self.request.headers.get('X-Smart-Receiver-CSRF','')
        # JSON and a session-bound custom header prevent cross-site form submission.
        if not isinstance(token,str) or not token.isascii() or len(token)!=64 or not hmac.compare_digest(token,self.csrf()):
            return self.respond({'error':'Invalid session or CSRF token. Reload the page.'},403)
        if self.request.headers.get('Content-Type','').split(';',1)[0].strip().lower()!='application/json':
            return self.respond({'error':'JSON required'},415)
        try:
            length=int(self.request.headers.get('Content-Length','0'))
            if not 0<length<=cfg.MAX_BYTES: raise ValueError('Invalid request size')
            payload=cfg.parse(self.get_body(max_size=cfg.MAX_BYTES))
            if not isinstance(payload,dict) or set(payload)!={'configuration','revision'}:
                raise ValueError('Invalid request')
            data=cfg.validate(payload['configuration'])
        except (ValueError,TypeError,KeyError,BodySizeError,UnicodeError,RecursionError) as error:
            return self.respond({'error':str(error)},400)
        if not operation_gate.acquire(blocking=False):
            return self.respond({'error':'Receiver operation in progress. Try again.'},409)
        try:
            current=cfg.load()
            if payload['revision']!=cfg.revision(current):
                return self.respond({'error':'Configuration changed in another session. Reload before saving.'},409)
            # Old orphaned assignments may be preserved for later recovery; new or modified
            # assignments must point to a real native profile and its current name.
            inventory=cfg.catalog()
            for key,assignment in data['assignments'].items():
                if current['assignments'].get(key)==assignment: continue
                if key not in inventory or inventory[key]['native_name']!=assignment['native_name']:
                    return self.respond({'error':'Unknown or renamed profile: '+key},400)
            cfg.save(data)
            self.respond({'revision':cfg.revision(data),'saved':True,'warnings':cfg.diagnostics(data,inventory)})
        except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
            logger.exception('Smart Receiver settings could not be saved')
            self.respond({'error':'Save failed; inspect server log.'},503)
        finally:
            operation_gate.release()
