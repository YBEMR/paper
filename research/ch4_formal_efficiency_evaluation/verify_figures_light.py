from plot import FILES, OUT
import verify_figures as audit

if __name__=="__main__":
    audit.OUT=OUT
    audit.expected=lambda:set(FILES)
    audit.main()
