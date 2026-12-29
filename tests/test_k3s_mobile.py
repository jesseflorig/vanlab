from pathlib import Path
import unittest

import jinja2
import yaml

FILES = Path(__file__).resolve().parents[1] / 'roles/kube-prometheus-stack/files'


class MobileTest(unittest.TestCase):
    def test_scope(self):
        import re
        route = yaml.safe_load((FILES / 'k3s-mobile-route.yaml').read_text())['spec']
        match = route['route']['matchers'][0]['value']
        for name in ('K3sMemoryHigh', 'K3sMemoryGrowing', 'VanlabHostOOMKill', 'VanlabMobileTest',
                     'VanlabRootDiskLow', 'VanlabRootDiskCritical', 'NvrHostDown',
                     'NvrRecordingHealthMissing', 'NvrRecordingFailure', 'NvrMqttTrustExpiring'):
            self.assertTrue(re.fullmatch(match, name))
        rules = yaml.safe_load((FILES / 'etcd.yaml').read_text())['spec']['groups'][0]['rules']
        for rule in rules:
            if 'alert' in rule:
                self.assertTrue(re.fullmatch(match, rule['alert']))
                self.assertEqual(rule['labels']['namespace'], 'monitoring')
        observer = FILES.parents[2] / 'deploy/mqtt-trust-observer/alerts.yaml'
        for rule in yaml.safe_load(observer.read_text())['spec']['groups'][0]['rules']:
            if 'alert' in rule:
                self.assertTrue(re.fullmatch(match, rule['alert']))
                self.assertEqual(rule['labels']['namespace'], 'monitoring')
        for name in ('VanlabMqttUnknown', 'VanlabEtcdUnknown', 'Watchdog', 'KubePodNotReady', 'NvrUnknown', 'NodeFilesystemAlmostOutOfSpace'):
            self.assertFalse(re.fullmatch(match, name))
        self.assertEqual(route['route']['routes'][0]['groupWait'], '0s')
        inhibition, = route['inhibitRules']
        self.assertEqual(inhibition['equal'], ['instance'])
        self.assertEqual(inhibition['sourceMatch'][0]['value'], 'VanlabRootDiskCritical')
        self.assertEqual(inhibition['targetMatch'][0]['value'], 'VanlabRootDiskLow')
        self.assertTrue(route['receivers'][0]['webhookConfigs'][0]['sendResolved'])

    def test_grouped_and_resolved(self):
        config = yaml.safe_load((FILES / 'k3s-mobile-automation.yaml').read_text())
        env = jinja2.Environment(undefined=jinja2.StrictUndefined)
        data = config['actions'][0]['data']
        for status in ('firing', 'resolved'):
            payload = dict(status=status, commonLabels=dict(severity='warning'),
                           alerts=[dict(status=status, annotations=dict(summary=n))
                                   for n in ('node1', 'node3')])
            render = lambda s: env.from_string(s).render(trigger=dict(json=payload))
            self.assertEqual(render(config['conditions'][0]['value_template']), 'True')
            self.assertIn(status.upper(), render(data['title']))
            for node in ('node1', 'node3'):
                self.assertIn(node, render(data['message']))


if __name__ == '__main__':
    unittest.main()
