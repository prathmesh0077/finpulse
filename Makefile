.PHONY: doctor setup build up down logs migrate seed-demo model-download test train evaluate
doctor setup build up down logs migrate seed-demo model-download test train evaluate:
	./infrastructure/finpulse $@
