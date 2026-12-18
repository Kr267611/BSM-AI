from app import checks


def test_amounts_read_indian_formats():
    got = dict((w, v) for w, v in checks.amounts("Total ₹1,03,7000? no: ₹10,37,000 hai, yaani 10.37 lakh ya 0.1037 cr. Year 2026."))
    assert 1037000.0 in got.values()
    assert any(abs(v - 1037000) < 1 for v in got.values() if v != 1037000.0)  # 10.37 lakh
    assert all(v != 2026 for v in got.values())  # a year is not an amount


def test_numbers_from_tools_pass_and_rounded_crore_passes():
    tool = [{"grand_total": {"Amount": 591116695.0, "rows": 758}}]
    assert checks.numbers_not_in_data("Total 591,116,695 hai, yaani 59.11 cr.", tool) == []


def test_made_up_number_is_caught():
    tool = [{"grand_total": {"Amount": 1037000}}]
    assert checks.numbers_not_in_data("Total ₹12,40,000 hai.", tool) == ["₹12,40,000"]


def test_numbers_the_user_wrote_are_fine():
    assert checks.numbers_not_in_data("2 lakh ke PO ke liye GM ka approval chahiye.", [], "2 lakh ka PO kaun approve karega?") == []


def test_gave_up_only_for_short_answers():
    assert checks.gave_up("Data mein nahi hai.")
    assert checks.gave_up("I'm sorry, but the requested information isn't available in the data.")
    long = ("'Purchase register' naam ki koi file nahi mili. Maine 'purchase', 'register' shabd dhoondhe. "
            "Milte-julte naam: Purchase Policy 2025, Grey Fabric Rates. Inme se koi hai, ya file ka poora naam batao?")
    assert not checks.gave_up(long)


def test_english_reply():
    assert checks.english_reply("The total amount for the Nigeria sheet is shown below along with the party wise split for you.")
    assert not checks.english_reply("Nigeria sheet ka total neeche hai, party-wise split bhi diya hai aur sabse bada Lagos hai.")
    assert not checks.english_reply("Hello!")  # too short to judge


def test_flags_combine():
    f = checks.flags("Total ₹99,99,999 hai.", [{"total": 5}], "total?", tool_errors=1)
    assert f[0].startswith("numbers_not_in_data") and "tool_errors: 1" in f


def test_amounts_quoted_from_a_document_are_fine():
    docs = [{"hits": [{"text": "₹50,000 se ₹5 lakh tak GM ka approval chahiye."}]}]
    assert checks.numbers_not_in_data("₹5 lakh tak GM approve karega.", docs) == []


def test_total_of_a_lakh_column_is_fine():
    sql = [{"columns": ["route", "lines", "value_lakh"], "rows": [["A", 1009, 1080.97], ["B", 116, 115.44], ["C", 111, 123.8]]}]
    assert checks.numbers_not_in_data("Kul 1,236 lines, net value ₹1,320.21 lakh.", sql) == []
    assert checks.numbers_not_in_data("Net value ₹1,999.00 lakh.", sql) == ["₹1,999.00 lakh"]


def test_english_answer_flagged_only_for_a_hindi_or_hinglish_question():
    answer = "The total amount for the Nigeria sheet is shown below along with the party wise split for you."
    assert "english_reply" not in checks.flags(answer, [], "What is the total for the Nigeria sheet?")
    assert "english_reply" in checks.flags(answer, [], "Nigeria sheet ka total kya hai?")
    assert "english_reply" in checks.flags(answer, [], "नाइजीरिया शीट का टोटल क्या है?")
