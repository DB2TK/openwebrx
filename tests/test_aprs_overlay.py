"""Execute actual parser code without native SDR dependencies or network."""
import ast
import datetime
import logging
from pathlib import Path
import re
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
file=ROOT/'owrx/aprs/__init__.py'
source=ast.parse(file.read_text())
names={'InvalidAprsPosition','decodeBase91','getSymbolData','fahrenheitToCelsius'}
globals_names={'encoding','altitudeRegex','thirdpartyeRegex','messageIdRegex','noHopPattern','knotsToKilometers','feetToMeters','milesToKilometers','inchesToMilimeters'}
nodes=[]
for node in source.body:
    if isinstance(node,(ast.ClassDef,ast.FunctionDef)) and node.name in names:
        nodes.append(node)
    if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id in globals_names:
        nodes.append(node)
    # Include the actual weather parser declarations used in regular packets.
    if isinstance(node,ast.ClassDef) and node.name=='AprsParser':
        parser=node
parser.bases=[ast.Name(id='object',ctx=ast.Load())]
parser.body=[node for node in parser.body if isinstance(node,ast.FunctionDef) and node.name in {
    'hasCompressedCoordinates','parseUncompressedCoordinates','parseCompressedCoordinates','parseRegularAprsData',
    'parseAprsData','parseThirdpartyAprsData','parseTimestamp','process','getHops','isDirect'
}]
nodes.append(parser)
ns={'re':re,'datetime':datetime.datetime,'timezone':datetime.timezone,'logger':logging.getLogger('aprs-test')}
exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),str(file),'exec'),ns)
Parser=ns['AprsParser']; Invalid=ns['InvalidAprsPosition']
def base91(value):
    chars=[]
    for _ in range(4):
        value,digit=divmod(value,91)
        chars.insert(0,chr(digit+33))
    return ''.join(chars)
def compressed(table,lat=52.0,lon=10.4):
    return table+base91(round((90-lat)*380926))+base91(round((180+lon)*190463))+'>   '
class Tests(unittest.TestCase):
    def setUp(self):self.p=Parser()
    def test_primary_alternate_and_letter_overlays(self):
        for table in '/\\ABCDEFGHIJKLMNOPQRSTUVWXYZ':
            r=self.p.parseRegularAprsData(compressed(table))
            self.assertEqual(r['type'],'compressed')
            self.assertEqual(r['symbol']['table'],table)
            self.assertAlmostEqual(r['lat'],52,places=5)
            self.assertAlmostEqual(r['lon'],10.4,places=5)
    def test_numeric_overlays(self):
        for i,table in enumerate('abcdefghij'):
            r=self.p.parseRegularAprsData(compressed(table))
            self.assertEqual(r['symbol']['table'],str(i))
            self.assertEqual(r['symbol']['tableindex'],ord(str(i))-33)
    def test_reported_L4_pattern_forwarded(self):
        raw='L4ABC1234>   '
        r=self.p.parseAprsData({'source':'TEST','destination':'APRS','path':[],'data':('}TEST2>APRS:!'+raw).encode()})
        self.assertEqual(r['type'],'thirdparty')
        self.assertEqual(r['forwarded']['type'],'compressed')
        self.assertEqual(r['forwarded']['symbol']['table'],'L')
    def test_uncompressed_overlays(self):
        for table in ('/','\\','L','3'):
            r=self.p.parseRegularAprsData('4903.50N'+table+'07201.75W> comment')
            self.assertEqual(r['type'],'regular');self.assertEqual(r['symbol']['table'],table)
            self.assertAlmostEqual(r['lat'],49+3.5/60)
            self.assertAlmostEqual(r['lon'],-72-1.75/60)
    def test_malformed_positions(self):
        for bad in ('','L4','z4ABC1234>   ','L{{{{{{{{>   ','LéABC1234>   ','9100.00N/00000.00E>','4960.00N/07201.75W>','4903.50X/07201.75W>'):
            with self.subTest(bad=bad),self.assertRaises(Invalid):self.p.parseRegularAprsData(bad)
    def test_malformed_position_does_not_log_error_traceback(self):
        d={'source':'TEST','destination':'APRS','path':[],'data':b'!L4'}
        with patch.object(ns['logger'],'debug') as debug,patch.object(ns['logger'],'exception') as exc:
            self.assertIsNone(self.p.process(d));debug.assert_called_once();exc.assert_not_called()
    def test_upstream_utc_date_kept(self):
        now=datetime.datetime.now(datetime.timezone.utc)
        result=datetime.datetime.fromtimestamp(self.p.parseTimestamp('123456h')/1000,datetime.timezone.utc)
        self.assertEqual(result.date(),now.date())
        self.assertEqual((result.hour,result.minute,result.second),(12,34,56))
if __name__=='__main__':unittest.main()
