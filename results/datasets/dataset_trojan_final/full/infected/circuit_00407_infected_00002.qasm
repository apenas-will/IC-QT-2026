OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
gate mcphase_135047023788304(param0) q0,q1 { cp(3*pi/2) q0,q1; }
gate mcphase_135046771374480(param0) q0,q1 { cp(3*pi/2) q0,q1; }
qreg q[3];
mcphase(pi/4) q[1],q[2];
cx q[2],q[1];
h q[2];
mcphase_135047023788304(3*pi/2) q[0],q[2];
h q[2];
h q[2];
mcphase_135046771374480(3*pi/2) q[1],q[2];
cx q[0],q[1];
h q[2];
csx q[1],q[2];
cx q[2],q[1];
cx q[0],q[1];
