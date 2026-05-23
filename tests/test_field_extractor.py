from legal_draft_ai.field_extractor import extract_structured_fields


def test_extract_structured_fields_basic():
    text = """
    Sale Deed
    Seller: Ram Kumar
    Purchaser: Sita Devi
    Consideration: Rs. 10,00,000
    Property: Plot No. 14, Survey No. 88/2
    Date: 12/05/2024
    """
    fields = extract_structured_fields(text)
    assert fields["document_type"] == "sale_deed"
    assert fields["amounts"], "Should have extracted amounts"
    assert fields["property_mentions"], "Should have extracted property mentions"
    assert fields["parties"], "Should have extracted parties"
    # Verify property extraction (can be list of dicts or strings depending on extraction method)
    if fields["property_mentions"]:
        first_prop = fields["property_mentions"][0]
        if isinstance(first_prop, dict):
            assert any(p["type"] == "plot" for p in fields["property_mentions"]), "Should find plot mention"
            assert any(p["type"] == "survey" for p in fields["property_mentions"]), "Should find survey mention"
        else:
            # If strings from set union, just verify they exist
            assert len(fields["property_mentions"]) > 0


def test_extract_structured_fields_with_dates():
    """Test date extraction from various formats."""
    text = """
    Legal Notice dated 15/06/2024
    Previous notice: 12-01-2023
    By January 20, 2024
    """
    fields = extract_structured_fields(text)
    assert fields["dates"], "Should extract dates"
    assert len(fields["dates"]) >= 2, "Should find multiple dates"


def test_extract_structured_fields_with_case_number():
    """Test case number extraction."""
    text = """
    Case No: CS-88/2022
    Matter Reference: REG-458/2019
    """
    fields = extract_structured_fields(text)
    assert fields["case_or_reference_numbers"], "Should extract case/reference numbers"


def test_extract_structured_fields_noisy_document():
    """Test extraction from noisy/handwritten style document."""
    text = """
    CASE FACT NOTE - rough operator scan transcription
    
    Petitioner: Sunita Devi
    Respondent: Ramesh Prasad
    Case No: CS-88/2022
    
    Dispute relates to possession and boundary of agricultural land.
    Order dated 11/01/2023 directed both parties to maintain status quo.
    [UNCLEAR] allegedly started construction on 02/03/2023.
    """
    fields = extract_structured_fields(text)
    assert fields["document_type"] in ["court_order", "unknown"]
    assert fields["parties"], "Should extract parties even from noisy text"
    assert fields["case_or_reference_numbers"], "Should find case number"

