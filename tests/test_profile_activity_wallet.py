import unittest
from unittest.mock import Mock

from cartel.api import PublicAPI
from cartel.copy import Copier
from cartel.license import apply_instance_config


def wallet(index):
    return '0x'+format(index,'040x')


class ProfileActivityWalletTests(unittest.TestCase):
    def api(self, activity_states, profile_wallet=''):
        api=PublicAPI.__new__(PublicAPI)
        api._resolved_activity_wallets={}
        api._profile_wallet_address=Mock(return_value=profile_wallet)
        api._activity_state=Mock(side_effect=lambda address:activity_states[address])
        return api

    def test_current_wallet_with_activity_wins_even_if_alternative_is_active(self):
        current,alternative=wallet(1),wallet(2)
        api=self.api({current:True,alternative:True})
        self.assertEqual(api.resolve(dict(wallet=current,walletAddress=alternative)),current)
        api._activity_state.assert_called_once_with(current)

    def test_switches_only_when_current_successfully_empty_and_alternative_active(self):
        current,alternative=wallet(1),wallet(2)
        api=self.api({current:False,alternative:True})
        self.assertEqual(api.resolve(dict(wallet=current,walletAddress=alternative)),alternative)
        self.assertEqual(api._activity_state.call_args_list[0].args,(current,))
        self.assertEqual(api._activity_state.call_args_list[1].args,(alternative,))

    def test_current_api_error_does_not_trigger_switch(self):
        current,alternative=wallet(1),wallet(2)
        api=self.api({current:None,alternative:True})
        self.assertEqual(api.resolve(dict(wallet=current,walletAddress=alternative)),current)
        api._activity_state.assert_called_once_with(current)

    def test_alternative_api_error_keeps_current_wallet(self):
        current,alternative=wallet(1),wallet(2)
        api=self.api({current:False,alternative:None})
        self.assertEqual(api.resolve(dict(wallet=current,walletAddress=alternative)),current)

    def test_primary_or_proxy_metadata_alone_does_not_authorize_switch(self):
        current=wallet(1)
        api=self.api({current:False})
        trader=dict(wallet=current,primaryAddress=wallet(2),proxyAddress=wallet(3),proxyWallet=wallet(4))
        self.assertEqual(api.resolve(trader),current)

    def test_profile_lookup_wallet_is_used_when_no_alternative_was_assigned(self):
        current,alternative=wallet(1),wallet(2)
        api=self.api({current:False,alternative:True},profile_wallet=alternative)
        self.assertEqual(api.resolve(dict(wallet=current,name='display only')),alternative)
        api._profile_wallet_address.assert_called_once_with(current)

    def test_copier_subscribes_only_to_the_selected_wallet(self):
        current,alternative=wallet(1),wallet(2)
        class Store:
            state=dict(event_intents={},entry_price_floor={},entry_no_retry={},
                entry_no_retry_meta={},recent_actions=[],manual_event_exits={},
                manual_resume_events={},entry_candidates=[],excluded_sources={})
            def opened(self):return []
            def commit(self,*args,**kwargs):pass
        class TestCopier(Copier):
            def prune_excluded_positions(self):pass
        api=Mock()
        api.resolve.return_value=alternative
        assigned=dict(name='Display only',wallet=current,walletAddress=alternative,multiplier=.1)
        config=dict(traders=[dict(assigned)],assigned_traders=[dict(assigned)],
            assigned_trader=dict(assigned),copy_both_outcomes=False,follow_source_changes=False,
            hold_until_resolution_events=[])
        bot=TestCopier(config,api,Store())
        self.assertEqual(bot.traders,[('Display only',alternative)])
        self.assertEqual(bot.c['_source_wallets'],{'Display only':alternative})
        self.assertEqual(bot._exclusive_copy_sources,[('Display only',alternative)])
        self.assertEqual(bot.assigned_traders[0]['name'],'Display only')

    def test_api_activity_payload_must_be_successfully_read(self):
        api=PublicAPI.__new__(PublicAPI)
        api.get=Mock(return_value={'data':[],'pagination':{'has_more':False}})
        self.assertIs(api._activity_state(wallet(1)),False)
        api.get.assert_called_once()
        api.get=Mock(return_value={'unexpected':[]})
        self.assertIsNone(api._activity_state(wallet(1)))

    def test_license_config_preserves_only_valid_profile_address_metadata(self):
        current,alternative=wallet(1),wallet(2)
        remote=dict(instanceId=1,traders=[dict(wallet=current,name='Display',
            walletAddress=alternative,proxyWallet=current,proxyAddress=current)],ratio=.1,
            marketCategories=[dict(code='sports',enabled=True,keywords=['sports'])],
            marketFilters={'sports':True})
        normalized=apply_instance_config({},remote)
        self.assertEqual(normalized['assigned_traders'][0]['walletAddress'],alternative)
        self.assertEqual(normalized['assigned_traders'][0]['wallet'],current)


if __name__=='__main__':
    unittest.main()
