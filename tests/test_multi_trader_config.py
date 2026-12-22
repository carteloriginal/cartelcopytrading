import datetime
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from cartel.copy import Copier, candidate, rename_source_labels
from cartel.license import LicenseError, LicenseSession, apply_instance_config
from cartel.trader_scale import configured_multiplier
from cartel.activity_watch import source_names_by_wallet
from cartel.live import LiveStore


def wallet(index):
    return '0x'+format(index, '040x')


def remote_config(count=1):
    traders=[dict(wallet=wallet(i+1),name=f'Trader {i+1}') for i in range(count)]
    return dict(instanceId=1,traders=traders,trader=traders[0] if traders else None,ratio=.1,
        marketFilters={'sports':True},
        marketCategories=[dict(code='sports',enabled=True,keywords=['sports'])],
        copyCombos=True,interfaceLanguage='en')


class MultiTraderConfigTests(unittest.TestCase):
    def test_license_config_accepts_one_two_and_ten_unique_wallets(self):
        for count in (1,2,10):
            with self.subTest(count=count):
                config=apply_instance_config({},remote_config(count))
                self.assertEqual(len(config['assigned_traders']),count)
                self.assertEqual(config['assigned_trader'],config['assigned_traders'][0])
                self.assertEqual({x['multiplier'] for x in config['assigned_traders']},{.1})
                self.assertEqual(config['ratio'],.1)

    def test_obsolete_price_and_duration_limits_are_ignored(self):
        remote=remote_config()
        remote['maxBuyPrice']=0.01
        remote['maxMarketDurationDays']='invalid legacy value'
        config=apply_instance_config({},remote)
        self.assertNotIn('max_price',config)
        self.assertNotIn('max_days',config)

    def test_duplicate_wallets_are_rejected(self):
        config=remote_config(2)
        config['traders'][1]['wallet']=config['traders'][0]['wallet']
        with self.assertRaisesRegex(LicenseError,'invalid trader assignment'):
            apply_instance_config({},config)

    def test_invalid_source_counts_are_rejected(self):
        for count in (0,11):
            with self.subTest(count=count),self.assertRaises(LicenseError):
                apply_instance_config({},remote_config(count))

    def test_assigned_traders_alias_is_supported(self):
        config=remote_config(2)
        config['assignedTraders']=config.pop('traders')
        normalized=apply_instance_config({},config)
        self.assertEqual(len(normalized['assigned_traders']),2)

    def test_legacy_single_trader_config_still_works(self):
        config=remote_config(1)
        config.pop('traders')
        normalized=apply_instance_config({},config)
        self.assertEqual(normalized['assigned_traders'][0]['wallet'],wallet(1))

    def test_license_heartbeat_accepts_a_source_list_update(self):
        session=LicenseSession(1,key='a'*64)
        try:
            now=1_800_000_000.0
            result=dict(valid=True,leaseExpiresAt=datetime.fromtimestamp(
                now+600,timezone.utc).isoformat(),accessToken='x'*40)
            with patch('cartel.license.time.time',return_value=now):
                session._accept(result,initial=True,remote_config=remote_config(1))
            updated=dict(remote_config(2),updatedAt='changed',limitOrders=True)
            renewed=dict(result,leaseExpiresAt=datetime.fromtimestamp(
                now+630,timezone.utc).isoformat())
            with patch('cartel.license.time.time',return_value=now+30):
                session._accept(renewed,remote_config=updated)
            self.assertIsNone(session._fatal)
            self.assertEqual(len(session.config['traders']),2)
            self.assertTrue(session.config['limitOrders'])
        finally:
            session._stop.set()

    def test_copy_permission_and_ratio_cover_every_assigned_trader(self):
        class Bot(Copier):pass
        bot=Copier.__new__(Bot)
        normalized=apply_instance_config({},remote_config(2))
        bot.c={'assigned_traders':normalized['assigned_traders'],
               'assigned_trader':normalized['assigned_trader'],'ratio':.1}
        bot.assigned_traders=normalized['assigned_traders']
        bot.traders=[(item['name'],item['wallet']) for item in normalized['assigned_traders']]
        for item in normalized['assigned_traders']:
            self.assertTrue(Copier.source_entry_allowed(bot,item['name']))
            self.assertEqual(configured_multiplier(bot,item['name']),.1)
        self.assertFalse(Copier.source_entry_allowed(bot,'Unassigned'))

    def test_candidate_sizes_matching_source_positions_at_shared_ratio(self):
        end=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()
        market=dict(conditionId='condition',clobTokenIds=['yes','no'],outcomes=['Yes','No'],
            question='Will team win?',slug='team-win',endDate=end,active=True,closed=False,
            acceptingOrders=True,feesEnabled=False,_tags=[{'slug':'sports'}])
        positions=[
            dict(asset='yes',source='Trader 1',size=100,avgPrice=.3,conditionId='condition'),
            dict(asset='yes',source='Trader 2',size=50,avgPrice=.4,conditionId='condition'),
        ]
        config=dict(max_spread=.05,buy_spread_filter=True,
            assigned_trader={'name':'Trader 1','multiplier':.1},
            assigned_traders=[dict(name='Trader 1',wallet=wallet(1),multiplier=.1),
                              dict(name='Trader 2',wallet=wallet(2),multiplier=.1)],
            traders=[dict(name='Trader 1',wallet=wallet(1)),dict(name='Trader 2',wallet=wallet(2))],
            _source_wallets={'Trader 1':wallet(1),'Trader 2':wallet(2)},
            market_categories=[dict(code='sports',enabled=True,keywords=['sports'])],
            market_filters={'sports':True})
        book={'asks':[{'price':.4,'size':100}], 'bids':[{'price':.39,'size':100}]}
        row,reason=candidate(market,positions,book,config,datetime.now(timezone.utc).timestamp())
        self.assertIsNone(reason)
        self.assertAlmostEqual(row['source_target_quantity'],15)
        self.assertEqual(row['sources'],['Trader 1','Trader 2'])
        self.assertEqual(row['source_wallets'],{'Trader 1':wallet(1),'Trader 2':wallet(2)})
        self.assertEqual(row['source_sizes'],{'Trader 1':100,'Trader 2':50})

    def test_source_refresh_keeps_removed_sources_only_for_existing_positions(self):
        class Guard:
            config=remote_config(1)
            config['traders'][0].update(name='Trader 3',wallet=wallet(3))
            config['trader']=config['traders'][0]
        class Store:
            display_config={}
            state={}
            def opened(self):
                return [dict(event_source='Trader 1',sources=['Trader 1'],
                    source_wallets={'Trader 1':wallet(1)})]
        class Bot(Copier):pass
        bot=Copier.__new__(Bot);bot.c={'_license_guard':Guard(),'assigned_traders':[
            dict(name='Trader 1',wallet=wallet(1),multiplier=.1)],
            'assigned_trader':dict(name='Trader 1',wallet=wallet(1),multiplier=.1)}
        bot.store=Store();bot.traders=[('Trader 1',wallet(1))]
        bot.api=Mock();bot.api.resolve.side_effect=lambda item:item['wallet']
        bot.assigned_traders=list(bot.c['assigned_traders'])
        bot._assigned_source_signature=Copier._source_signature(bot.assigned_traders)
        bot._exclusive_copy_sources=list(bot.traders);bot._source_registry_checked_at=100
        bot._active_copy_source_wallets={};bot._source_registry_available=True
        bot.error_logger=lambda _:None
        self.assertTrue(Copier.refresh_assigned_traders(bot))
        self.assertEqual(bot.traders,[('Trader 3',wallet(3)),('Trader 1',wallet(1))])
        self.assertTrue(Copier.source_entry_allowed(bot,'Trader 3'))
        self.assertFalse(Copier.source_entry_allowed(bot,'Trader 1'))

    def test_display_name_refresh_retags_state_by_wallet_without_restarting(self):
        old=remote_config(2)
        old_items=[dict(item,multiplier=.1) for item in old['traders']]
        new=remote_config(2)
        new['traders'][0]['name']='Updated Alpha'
        new['traders'][1]['name']='Updated Beta'
        new['trader']=new['traders'][0]
        new['ratio']=.2
        class Guard:
            config=new
        class Store:
            display_config={}
            def __init__(self):
                self.state={
                    'positions':{'condition':dict(status='open',
                        event_source='Trader 1',sources=['Trader 1','Trader 2'],
                        source_wallets={'Trader 1':wallet(1),'Trader 2':wallet(2)},
                        source_sizes={'Trader 1':100,'Trader 2':50},quantity=20,cost=8)},
                    'event_scales':{'event':dict(source='Trader 1',
                        budget_source_sizes={'condition':{'Trader 1':100}})},
                    'recent_actions':[dict(kind='BUY_ADD',copy_source='Trader 1',
                        sources=['Trader 1','Trader 2'])]}
            def opened(self):
                return [p for p in self.state['positions'].values() if p.get('status')=='open']
            def commit(self,kind,data):
                self.asserted_kind=kind
                self.asserted_data=data
                rename_source_labels(self.state,data['renames'],data['walletNames'])
        class SourceWatch:
            def rename_sources(self,renames):self.renames=dict(renames)
        class Bot(Copier):pass
        bot=Copier.__new__(Bot)
        bot.c={'_license_guard':Guard(),'assigned_traders':old_items,
               'assigned_trader':old_items[0],'ratio':.1}
        bot.store=Store();bot.api=Mock()
        bot.api.resolve.side_effect=lambda item:item['wallet']
        bot.assigned_traders=old_items
        bot.traders=[(item['name'],item['wallet']) for item in old_items]
        bot._assigned_source_signature=Copier._source_signature(old_items)
        bot._exclusive_copy_sources=list(bot.traders)
        bot._source_registry_checked_at=100;bot._active_copy_source_wallets={}
        bot._source_registry_available=True;bot.error_logger=lambda _:None
        bot.source_watch=SourceWatch()
        bot.groups={'condition':[dict(sources=['Trader 1'],
            source_wallets={'Trader 1':wallet(1)},source_sizes={'Trader 1':100})]}

        self.assertTrue(Copier.refresh_assigned_traders(bot))
        self.assertEqual(bot.traders,[('Updated Alpha',wallet(1)),('Updated Beta',wallet(2))])
        self.assertEqual(bot.api.resolve.call_count,0)
        position=bot.store.state['positions']['condition']
        self.assertEqual(position['event_source'],'Updated Alpha')
        self.assertEqual(position['sources'],['Updated Alpha','Updated Beta'])
        self.assertEqual(position['source_wallets'],
                         {'Updated Alpha':wallet(1),'Updated Beta':wallet(2)})
        self.assertEqual(position['source_sizes'],{'Updated Alpha':100,'Updated Beta':50})
        self.assertEqual((position['quantity'],position['cost']),(20,8))
        self.assertEqual(bot.store.state['event_scales']['event']['source'],'Updated Alpha')
        self.assertEqual(bot.store.state['recent_actions'][0]['copy_source'],'Updated Alpha')
        self.assertEqual(bot.groups['condition'][0]['sources'],['Updated Alpha'])
        self.assertEqual(bot.source_watch.renames,
                         {'Trader 1':'Updated Alpha','Trader 2':'Updated Beta'})
        # ActivityWatch uses this live wallet-to-name map when attributing the
        # next confirmed trade notification; it does not cache the old label.
        names=source_names_by_wallet(bot.traders)
        self.assertEqual(names[wallet(1)],'Updated Alpha')
        self.assertEqual(names[wallet(2)],'Updated Beta')

    def test_source_name_update_uses_live_journal_reducer(self):
        with tempfile.TemporaryDirectory() as root:
            store=LiveStore(root,100)
            store.state['positions']={'condition':dict(status='open',
                condition='condition',
                event_source='Old name',sources=['Old name'],
                source_wallets={'Old name':wallet(1)},source_sizes={'Old name':30},
                quantity=12,cost=5)}
            prior_sequence=store.state['seq']
            store.commit('LIVE_SOURCE_NAMES_UPDATED',dict(
                renames={'Old name':'Current name'},walletNames={wallet(1):'Current name'}))
            position=store.state['positions']['condition']
            self.assertEqual(store.state['seq'],prior_sequence+1)
            self.assertEqual(position['event_source'],'Current name')
            self.assertEqual(position['sources'],['Current name'])
            self.assertEqual(position['source_wallets'],{'Current name':wallet(1)})
            self.assertEqual(position['source_sizes'],{'Current name':30})
            self.assertEqual((position['quantity'],position['cost']),(12,5))


if __name__=='__main__':
    unittest.main()
