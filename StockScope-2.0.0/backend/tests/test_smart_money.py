from app.smart_money import compare_holding, issuer_matches, normalize_company_name, parse_info_table


SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer>
    <titleOfClass>COM</titleOfClass>
    <cusip>037833100</cusip>
    <value>150000</value>
    <shrsOrPrnAmt><sshPrnamt>1000000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
    <investmentDiscretion>SOLE</investmentDiscretion>
  </infoTable>
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer>
    <titleOfClass>COM</titleOfClass>
    <cusip>037833100</cusip>
    <value>50000</value>
    <shrsOrPrnAmt><sshPrnamt>300000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
    <investmentDiscretion>SOLE</investmentDiscretion>
  </infoTable>
  <infoTable>
    <nameOfIssuer>APPLE INC</nameOfIssuer>
    <titleOfClass>CALL</titleOfClass>
    <cusip>037833100</cusip>
    <value>25000</value>
    <putCall>CALL</putCall>
    <shrsOrPrnAmt><sshPrnamt>200000</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt>
  </infoTable>
</informationTable>
"""


def test_parse_13f_info_table_aggregates_duplicate_cusips_and_skips_options():
    rows = parse_info_table(SAMPLE_XML)
    assert list(rows) == ["037833100"]
    assert rows["037833100"]["issuer"] == "APPLE INC"
    assert rows["037833100"]["shares"] == 1_300_000
    assert rows["037833100"]["value_usd"] == 200_000_000


def test_company_name_matching_ignores_common_legal_suffixes():
    assert normalize_company_name("Apple Inc.") == "APPLE"
    assert issuer_matches("Apple Inc.", "APPLE INC")
    assert issuer_matches("Berkshire Hathaway Inc.", "BERKSHIRE HATHAWAY INC")
    assert not issuer_matches("Apple Inc.", "Microsoft Corporation")


def test_quarterly_position_changes_are_labeled_conservatively():
    previous = {"shares": 1000, "value_usd": 100000}
    assert compare_holding({"shares": 1200, "value_usd": 120000}, previous)["action"] == "Added"
    assert compare_holding({"shares": 800, "value_usd": 80000}, previous)["action"] == "Reduced"
    assert compare_holding(previous, previous)["action"] == "Held"
    assert compare_holding(previous, None)["action"].startswith("New")
    assert compare_holding(None, previous)["action"].startswith("Exited")
